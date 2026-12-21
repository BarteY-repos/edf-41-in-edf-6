// EDF6 NAV clearance in C++: the numbers of fresh_navmesh_clearance.py (build_clearance_seed_stage_a and
// build_edge_pair_stage for the changed faces of one tile), bit for bit, many times faster and on all cores.
//
// Every formula is the Python one with the same operations in the same order, in IEEE double with no fused
// multiply-add (built without /arch:AVX2, /fp:precise, contraction off below). Where Python itself does
// something of its own, this does the same:
//   * math.hypot is CPython 3.12's vector_norm (Modules/mathmodule.c), not the C library hypot;
//   * sum() of floats is CPython 3.12's Neumaier summation (Python/bltinmodule.c);
//   * min(a, b) keeps a unless b < a, max(a, b) keeps a unless b > a (this matters for -0.0);
//   * sorted(..., reverse=True) and list.sort are stable;
//   * struct.pack("<f") rounds to the nearest float32, as a cast does here.
// Anything Python would stop on (a bad index, a NaN to sort or to turn into an int, a float32 overflow) makes this
// return an error instead; the caller then runs the Python code, which stops in the same way.
//
// Plain C ABI (ctypes), so it does not depend on the Python version. Python side: nav_backend/nav_native.py.
// Build: build_speed_helpers.cmd next to this file.

#include <algorithm>
#include <atomic>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#if defined(_MSC_VER)
#pragma fp_contract(off)
#pragma float_control(precise, on)
#define EXPORT extern "C" __declspec(dllexport)
#else
#pragma STDC FP_CONTRACT OFF
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {

constexpr int ABI_VERSION = 1;
constexpr double EPS = 1.0e-12;
constexpr double BOUND_SLACK = 9.0e-11;
constexpr int CLEARANCE_MAX = 254;
constexpr int MCP_INTERPOLANT_MAX = 253;
constexpr int SAMPLES = 129;

struct Stop : std::runtime_error {  // what Python would raise
    using std::runtime_error::runtime_error;
};

inline double py_min(double a, double b) { return b < a ? b : a; }
inline double py_max(double a, double b) { return b > a ? b : a; }

// ---- CPython 3.12 math.hypot ------------------------------------------------------------------------------------
struct DL {
    double hi, lo;
};
inline DL dl_fast_sum(double a, double b) {
    double x = a + b;
    double y = (a - x) + b;
    return {x, y};
}
inline DL dl_mul(double x, double y) {
    double z = x * y;
    double zz = std::fma(x, y, -z);
    return {z, zz};
}
double vector_norm(int n, double* vec, double max, bool found_nan) {
    double x, h, scale, csum = 1.0, frac1 = 0.0, frac2 = 0.0;
    DL pr, sm;
    int max_e;
    if (std::isinf(max)) return max;
    if (found_nan) return std::nan("");
    if (max == 0.0 || n <= 1) return max;
    std::frexp(max, &max_e);
    if (max_e < -1023) {
        for (int i = 0; i < n; i++) vec[i] /= DBL_MIN;
        return DBL_MIN * vector_norm(n, vec, max / DBL_MIN, found_nan);
    }
    scale = std::ldexp(1.0, -max_e);
    for (int i = 0; i < n; i++) {
        x = vec[i];
        x *= scale;
        pr = dl_mul(x, x);
        sm = dl_fast_sum(csum, pr.hi);
        csum = sm.hi;
        frac1 += pr.lo;
        frac2 += sm.lo;
    }
    h = std::sqrt(csum - 1.0 + (frac1 + frac2));
    pr = dl_mul(-h, h);
    sm = dl_fast_sum(csum, pr.hi);
    csum = sm.hi;
    frac1 += pr.lo;
    frac2 += sm.lo;
    x = csum - 1.0 + (frac1 + frac2);
    h += x / (2.0 * h);
    return h / scale;
}
double py_hypot(double a, double b) {
    double v[2] = {std::fabs(a), std::fabs(b)};
    double max = 0.0;
    bool nan = false;
    for (double x : v) {
        nan |= std::isnan(x);
        if (x > max) max = x;
    }
    return vector_norm(2, v, max, nan);
}

// ---- CPython 3.12 sum() of floats (starting from the int 0) ------------------------------------------------------
double py_sum(const std::vector<double>& v) {
    double f = 0.0 + v[0];
    double c = 0.0;
    for (size_t k = 1; k < v.size(); k++) {
        double x = v[k];
        double t = f + x;
        if (std::fabs(f) >= std::fabs(x)) {
            c += (f - t) + x;
        } else {
            c += (x - t) + f;
        }
        f = t;
    }
    if (c != 0.0 && std::isfinite(c)) f += c;
    return f;
}

// ---- quantization (ClearanceProfile) ----------------------------------------------------------------------------
inline double f32(double x) {  // struct.unpack("<f", struct.pack("<f", x))[0]
    float y = static_cast<float>(x);
    if (std::isinf(y) && std::isfinite(x)) throw Stop("float32 overflow");
    return static_cast<double>(y);
}
// max(lo, min(hi, int(x))): int() truncates toward zero and stops on what is not finite
inline int py_int_clamped(double x, int lo, int hi) {
    if (!std::isfinite(x)) throw Stop("int() of a float that is not finite");
    double t = std::trunc(x);
    if (t > hi) return hi;
    if (t < lo) return lo;
    return static_cast<int>(t);
}

struct Profile {
    double ceiling, bias, real_to_int, near_sq;

    int quantize_clearance(double value) const {
        double scaled = f32(f32(value - bias) * f32(real_to_int));
        return py_int_clamped(scaled, 0, CLEARANCE_MAX);
    }
    int quantize_mcp_clearance(double value) const {
        int q = quantize_clearance(value);
        if (value > bias && q == 0) return 1;
        return q;
    }
    static int quantize_interpolant(double t) {
        double x = f32(f32(t) * f32(static_cast<double>(MCP_INTERPOLANT_MAX)) + f32(0.5));
        return py_int_clamped(x, 0, MCP_INTERPOLANT_MAX);
    }
};

// ---- geometry -----------------------------------------------------------------------------------------------------
struct P2 {
    double x, z;
};
struct Seg {  // BoundarySegment(a, b)
    P2 a, b;
};

double segment_segment_distance_sq(P2 p1, P2 q1, P2 p2, P2 q2) {
    double p1x = p1.x, p1z = p1.z, p2x = p2.x, p2z = p2.z;
    double d1x = q1.x - p1x, d1z = q1.z - p1z;
    double d2x = q2.x - p2x, d2z = q2.z - p2z;
    double rx = p1x - p2x, rz = p1z - p2z;
    double a = d1x * d1x + d1z * d1z;
    double e = d2x * d2x + d2z * d2z;
    double f = d2x * rx + d2z * rz;
    double s, t;
    if (a <= EPS && e <= EPS) return rx * rx + rz * rz;
    if (a <= EPS) {
        s = 0.0;
        t = f / e;
        t = t < 1.0 ? t : 1.0;
        t = t > 0.0 ? t : 0.0;
    } else {
        double c = d1x * rx + d1z * rz;
        if (e <= EPS) {
            t = 0.0;
            s = -c / a;
            s = s < 1.0 ? s : 1.0;
            s = s > 0.0 ? s : 0.0;
        } else {
            double b = d1x * d2x + d1z * d2z;
            double den = a * e - b * b;
            if (std::fabs(den) > EPS) {
                s = (b * f - c * e) / den;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            } else {
                s = 0.0;
            }
            t = (b * s + f) / e;
            if (t < 0.0) {
                t = 0.0;
                s = -c / a;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            } else if (t > 1.0) {
                t = 1.0;
                s = (b - c) / a;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            }
        }
    }
    double dx = (p1x + d1x * s) - (p2x + d2x * t);
    double dz = (p1z + d1z * s) - (p2z + d2z * t);
    return dx * dx + dz * dz;
}

struct Closest {
    double c1x, c1z, c2x, c2z, d2;
};
Closest closest_2d(P2 p1, P2 q1, P2 p2, P2 q2) {  // _closest_2d
    double p1x = p1.x, p1z = p1.z, p2x = p2.x, p2z = p2.z;
    double d1x = q1.x - p1x, d1z = q1.z - p1z;
    double d2x = q2.x - p2x, d2z = q2.z - p2z;
    double rx = p1x - p2x, rz = p1z - p2z;
    double a = d1x * d1x + d1z * d1z;
    double e = d2x * d2x + d2z * d2z;
    double f = d2x * rx + d2z * rz;
    double s, t;
    if (a <= EPS && e <= EPS) return {p1x, p1z, p2x, p2z, rx * rx + rz * rz};
    if (a <= EPS) {
        s = 0.0;
        t = f / e;
        t = t < 1.0 ? t : 1.0;
        t = t > 0.0 ? t : 0.0;
    } else {
        double c = d1x * rx + d1z * rz;
        if (e <= EPS) {
            t = 0.0;
            s = -c / a;
            s = s < 1.0 ? s : 1.0;
            s = s > 0.0 ? s : 0.0;
        } else {
            double b = d1x * d2x + d1z * d2z;
            double den = a * e - b * b;
            if (std::fabs(den) > EPS) {
                s = (b * f - c * e) / den;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            } else {
                s = 0.0;
            }
            t = (b * s + f) / e;
            if (t < 0.0) {
                t = 0.0;
                s = -c / a;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            } else if (t > 1.0) {
                t = 1.0;
                s = (b - c) / a;
                s = s < 1.0 ? s : 1.0;
                s = s > 0.0 ? s : 0.0;
            }
        }
    }
    double c1x = p1x + d1x * s, c1z = p1z + d1z * s;
    double c2x = p2x + d2x * t, c2z = p2z + d2z * t;
    double dx = c1x - c2x, dz = c1z - c2z;
    return {c1x, c1z, c2x, c2z, dx * dx + dz * dz};
}

// ---- the mesh of one tile -----------------------------------------------------------------------------------------
struct Mesh {
    int nv = 0, nh = 0, nf = 0;
    std::vector<int32_t> face, start, twin;  // per half-edge; twin -1 = None
    std::vector<P2> from, to;                // _memo_points: (xz[start], xz[end])
    std::vector<std::vector<int32_t>> by_face;
    // _wall_near: half-edges without a twin in cells of `cell`
    double cell = 1.0;
    std::unordered_map<int64_t, std::vector<int32_t>> cells;
};

inline int64_t cell_key(long long i, long long j) {
    return static_cast<int64_t>((static_cast<uint64_t>(i) << 32) ^ (static_cast<uint64_t>(j) & 0xffffffffULL));
}

inline long long py_floor(double x) {
    if (!std::isfinite(x)) throw Stop("floor of a float that is not finite");
    return static_cast<long long>(std::floor(x));
}

void build_walls(Mesh& m, double max_distance) {
    m.cell = py_max(max_distance, 1.0);
    for (int ei = 0; ei < m.nh; ei++) {
        if (m.twin[ei] >= 0) continue;
        P2 a = m.from[ei], b = m.to[ei];
        long long i0 = py_floor(py_min(a.x, b.x) / m.cell), i1 = py_floor(py_max(a.x, b.x) / m.cell);
        long long j0 = py_floor(py_min(a.z, b.z) / m.cell), j1 = py_floor(py_max(a.z, b.z) / m.cell);
        for (long long i = i0; i <= i1; i++)
            for (long long j = j0; j <= j1; j++) m.cells[cell_key(i, j)].push_back(ei);
    }
}

bool wall_near(const Mesh& m, P2 root_a, P2 root_b, double max_distance, double max_dist_sq) {
    if (m.cells.empty()) return false;
    double reach = max_distance + 1.0;
    long long i0 = py_floor((py_min(root_a.x, root_b.x) - reach) / m.cell);
    long long i1 = py_floor((py_max(root_a.x, root_b.x) + reach) / m.cell);
    long long j0 = py_floor((py_min(root_a.z, root_b.z) - reach) / m.cell);
    long long j1 = py_floor((py_max(root_a.z, root_b.z) + reach) / m.cell);
    for (long long i = i0; i <= i1; i++) {
        for (long long j = j0; j <= j1; j++) {
            auto it = m.cells.find(cell_key(i, j));
            if (it == m.cells.end()) continue;
            for (int32_t ei : it->second) {
                P2 right = m.from[ei], left = m.to[ei];
                if (segment_segment_distance_sq(left, right, root_a, root_b) <= max_dist_sq) return true;
            }
        }
    }
    return false;
}

struct Scratch {
    std::vector<P2> root_a, root_b, normals;
    struct Item {
        int32_t face, root;
        double incoming;
    };
    std::vector<Item> queue;
    std::unordered_map<int64_t, double> visited;
    std::unordered_set<int32_t> visited_boundary;
};

// gather_boundary_segments
void gather(const Mesh& m, int face_index, double max_distance, std::vector<Seg>& boundary, Scratch& s) {
    boundary.clear();
    s.root_a.clear();
    s.root_b.clear();
    s.normals.clear();
    s.queue.clear();
    s.visited.clear();
    s.visited_boundary.clear();
    const double max_dist_sq_seed = max_distance * max_distance;
    for (int32_t ei : m.by_face[face_index]) {
        P2 a = m.from[ei], b = m.to[ei];
        if (m.twin[ei] < 0) {
            boundary.push_back({a, b});
            continue;
        }
        double evx = b.x - a.x, evz = b.z - a.z;
        double mag = py_hypot(evx, evz);
        if (mag <= EPS) continue;
        P2 normal{-evz / mag, evx / mag};
        int32_t root_idx = static_cast<int32_t>(s.root_a.size());
        s.root_a.push_back(a);
        s.root_b.push_back(b);
        s.normals.push_back(normal);
        if (!wall_near(m, a, b, max_distance, max_dist_sq_seed)) continue;
        int32_t other_face = m.face[m.twin[ei]];
        s.queue.push_back({other_face, root_idx, normal.x * a.x + normal.z * a.z});
    }
    const int64_t nroots = static_cast<int64_t>(s.root_a.size());
    const double max_dist_sq = max_distance * max_distance;
    for (size_t qhead = 0; qhead < s.queue.size(); qhead++) {
        Scratch::Item item = s.queue[qhead];
        int64_t key = static_cast<int64_t>(item.face) * nroots + item.root;
        auto found = s.visited.find(key);
        if (found != s.visited.end() && found->second <= item.incoming) continue;
        s.visited[key] = item.incoming;
        double incoming = item.incoming;
        P2 root_a = s.root_a[item.root], root_b = s.root_b[item.root];
        double nx = s.normals[item.root].x, nz = s.normals[item.root].z;
        for (int32_t ei : m.by_face[item.face]) {
            P2 right = m.from[ei], left = m.to[ei];
            double lp = nx * left.x + nz * left.z;
            double rp = nx * right.x + nz * right.z;
            if (!(lp > incoming || rp > incoming)) continue;
            if (segment_segment_distance_sq(left, right, root_a, root_b) > max_dist_sq) continue;
            if (m.twin[ei] >= 0) {
                int32_t other = m.face[m.twin[ei]];
                if (other == face_index) continue;
                double outgoing = py_max(py_min(rp, lp), incoming);
                s.queue.push_back({other, item.root, outgoing});
            } else {
                if (s.visited_boundary.count(ei)) continue;
                if (lp >= incoming && rp >= incoming) s.visited_boundary.insert(ei);
                // _clip_boundary_segment
                if (lp < incoming || rp < incoming) {
                    double den = rp - lp;
                    double t = std::fabs(den) > EPS ? (incoming - lp) / den : 0.0;
                    P2 clipped{left.x + (right.x - left.x) * t, left.z + (right.z - left.z) * t};
                    if (lp < incoming) {
                        left = clipped;
                    } else {
                        right = clipped;
                    }
                }
                boundary.push_back({right, left});
            }
        }
    }
}

// ---- MCP ----------------------------------------------------------------------------------------------------------
struct PSeg {
    double ax, az, dx, dz, den, min_x, max_x, min_z, max_z;
};

void prepare(const std::vector<Seg>& boundaries, std::vector<PSeg>& out) {
    out.clear();
    for (const Seg& be : boundaries) {
        double ax = be.a.x, az = be.a.z;
        double dx = be.b.x - ax, dz = be.b.z - az;
        double bx = ax + dx, bz = az + dz;
        out.push_back({ax, az, dx, dz, dx * dx + dz * dz, py_min(ax, bx), py_max(ax, bx), py_min(az, bz),
                       py_max(az, bz)});
    }
}

void filter_prepared(P2 a, P2 b, const std::vector<PSeg>& segments, double ceiling, std::vector<PSeg>& out) {
    double bx = a.x + (b.x - a.x);
    double bz = a.z + (b.z - a.z);
    double min_px = py_min(a.x, bx), max_px = py_max(a.x, bx);
    double min_pz = py_min(a.z, bz), max_pz = py_max(a.z, bz);
    double bound = ceiling;
    for (const PSeg& s : segments) {
        double dx = py_max(std::fabs(min_px - s.max_x), std::fabs(max_px - s.min_x));
        double dz = py_max(std::fabs(min_pz - s.max_z), std::fabs(max_pz - s.min_z));
        bound = py_min(bound, py_hypot(dx, dz));
    }
    out.clear();
    for (const PSeg& s : segments) {
        if (min_px - s.max_x <= bound && s.min_x - max_px <= bound && min_pz - s.max_z <= bound &&
            s.min_z - max_pz <= bound)
            out.push_back(s);
    }
}

double clearance_at(double t, P2 a, P2 b, const std::vector<PSeg>& segments, double ceiling) {
    double px = a.x + (b.x - a.x) * t;
    double pz = a.z + (b.z - a.z) * t;
    double best = ceiling;
    for (const PSeg& s : segments) {
        if (s.min_x - px >= best || px - s.max_x >= best || s.min_z - pz >= best || pz - s.max_z >= best) continue;
        double apx = px - s.ax, apz = pz - s.az;
        double distance;
        if (s.den <= EPS) {
            distance = py_hypot(apx, apz);
        } else {
            double u = (apx * s.dx + apz * s.dz) / s.den;
            if (u <= 0.0) {
                u = 0.0;
            } else if (u >= 1.0) {
                u = 1.0;
            }
            distance = py_hypot(px - (s.ax + s.dx * u), pz - (s.az + s.dz * u));
        }
        if (distance < best) {
            best = distance;
            if (best == 0.0) break;
        }
    }
    return best;
}

double bracket_bound(P2 a, P2 b, const std::vector<PSeg>& segments, double lo, double hi, double ceiling) {
    P2 ends[2] = {{a.x + (b.x - a.x) * lo, a.z + (b.z - a.z) * lo}, {a.x + (b.x - a.x) * hi, a.z + (b.z - a.z) * hi}};
    double best = ceiling;
    for (const PSeg& s : segments) {
        double worst = 0.0;
        for (const P2& p : ends) {
            double apx = p.x - s.ax, apz = p.z - s.az;
            double distance;
            if (s.den <= EPS) {
                distance = py_hypot(apx, apz);
            } else {
                double u = (apx * s.dx + apz * s.dz) / s.den;
                if (u <= 0.0) {
                    u = 0.0;
                } else if (u >= 1.0) {
                    u = 1.0;
                }
                distance = py_hypot(p.x - (s.ax + s.dx * u), p.z - (s.az + s.dz * u));
            }
            if (distance > worst) worst = distance;
            if (worst >= best) break;
        }
        if (worst < best) best = worst;
    }
    return best;
}

struct TC {
    double t, c;
};

TC golden_max(P2 a, P2 b, const std::vector<PSeg>& segments, double ceiling, double lo, double hi) {
    const double phi = (std::sqrt(5.0) - 1.0) * 0.5;
    double x1 = hi - phi * (hi - lo);
    double x2 = lo + phi * (hi - lo);
    double y1 = clearance_at(x1, a, b, segments, ceiling);
    double y2 = clearance_at(x2, a, b, segments, ceiling);
    for (int k = 0; k < 42; k++) {
        if (y1 < y2) {
            lo = x1;
            x1 = x2;
            y1 = y2;
            x2 = lo + phi * (hi - lo);
            y2 = clearance_at(x2, a, b, segments, ceiling);
        } else {
            hi = x2;
            x2 = x1;
            y2 = y1;
            x1 = hi - phi * (hi - lo);
            y1 = clearance_at(x1, a, b, segments, ceiling);
        }
    }
    return y1 >= y2 ? TC{x1, y1} : TC{x2, y2};
}

struct Mcp {
    double interpolant, clearance, vertex_clearance;
};

struct McpScratch {
    std::vector<PSeg> all, near_prepared, segments;
    std::vector<Seg> near;
};

Mcp find_mcp(P2 a, P2 b, const std::vector<Seg>& boundaries, const Profile& profile, McpScratch& w) {
    const double ceiling = profile.ceiling;
    prepare(boundaries, w.all);
    double c_half = clearance_at(0.5, a, b, w.all, ceiling);
    double c0 = clearance_at(0.0, a, b, w.all, ceiling);
    double c1 = clearance_at(1.0, a, b, w.all, ceiling);
    double vertex_clearance = c0;
    if (c_half >= ceiling - 1.0e-7) return {0.5, ceiling, vertex_clearance};
    if (c0 >= ceiling - 1.0e-7) return {0.0, ceiling, vertex_clearance};
    if (c1 >= ceiling - 1.0e-7) return {1.0, ceiling, vertex_clearance};

    w.near.clear();
    for (const Seg& be : boundaries)
        if (segment_segment_distance_sq(a, b, be.a, be.b) <= profile.near_sq) w.near.push_back(be);
    prepare(w.near, w.near_prepared);
    filter_prepared(a, b, w.near_prepared, ceiling, w.segments);
    const std::vector<PSeg>& segments = w.segments;

    double xs[SAMPLES], ys[SAMPLES];
    for (int i = 0; i < SAMPLES; i++) xs[i] = static_cast<double>(i) / static_cast<double>(SAMPLES - 1);
    for (int i = 0; i < SAMPLES; i++) ys[i] = clearance_at(xs[i], a, b, segments, ceiling);
    int candidates[SAMPLES + 1];
    int ncand = 0;
    candidates[ncand++] = 0;
    candidates[ncand++] = SAMPLES - 1;
    for (int i = 1; i < SAMPLES - 1; i++)
        if (ys[i] >= ys[i - 1] && ys[i] >= ys[i + 1]) candidates[ncand++] = i;

    auto refine = [&](int i) -> TC {
        if (i == 0) return {0.0, ys[0]};
        if (i == SAMPLES - 1) return {1.0, ys[SAMPLES - 1]};
        return golden_max(a, b, segments, ceiling, xs[i - 1], xs[i + 1]);
    };

    int peak = candidates[0];
    for (int k = 1; k < ncand; k++)
        if (ys[candidates[k]] > ys[peak]) peak = candidates[k];
    TC peak_refined = refine(peak);
    double reach = py_hypot(b.x - a.x, b.z - a.z) / static_cast<double>(SAMPLES - 1);
    double floor_ = peak_refined.c - 1.0e-6;

    double best_t = 0.0, best_c = -1.0;
    for (int k = 0; k < ncand; k++) {
        int i = candidates[k];
        if (i != peak && py_min(ceiling, ys[i] + reach) < floor_) continue;
        if (best_c >= ceiling && 0 < i && xs[i - 1] > best_t) continue;
        if (i != peak && 0 < i && i < SAMPLES - 1 && xs[i - 1] >= best_t &&
            bracket_bound(a, b, segments, xs[i - 1], xs[i + 1], ceiling) <= best_c + BOUND_SLACK)
            continue;
        TC r = i == peak ? peak_refined : refine(i);
        if (r.c > best_c + 1.0e-10 || (std::fabs(r.c - best_c) <= 1.0e-10 && r.t < best_t)) {
            best_t = r.t;
            best_c = r.c;
        }
    }
    return {best_t, py_min(ceiling, best_c), vertex_clearance};
}

// ---- edge pairs ---------------------------------------------------------------------------------------------------
struct Trav {
    int32_t ei;
    P2 a, b, p;
    double clearance;
};

struct Part {
    int32_t seg;
    double dist;
};

void stable_sort_by_dist(std::vector<Part>& v) {
    for (const Part& p : v)
        if (std::isnan(p.dist)) throw Stop("NaN to sort");
    std::stable_sort(v.begin(), v.end(), [](const Part& x, const Part& y) { return x.dist < y.dist; });
}

void partition_for_pair(const std::vector<Seg>& boundaries, P2 start_mcp, P2 end_mcp, P2 centroid,
                        const Profile& profile, std::vector<Part>& left, std::vector<Part>& right) {
    left.clear();
    right.clear();
    double sx = start_mcp.x, sz = start_mcp.z;
    double vx = end_mcp.x - sx, vz = end_mcp.z - sz;
    double vv = vx * vx + vz * vz;
    if (vv <= EPS) {
        for (size_t k = 0; k < boundaries.size(); k++) right.push_back({static_cast<int32_t>(k), 0.0});
        return;
    }
    double mag = std::sqrt(vv);
    double nx = -vz / mag, nz = vx / mag;
    double near_centre = profile.ceiling / 127.0;
    bool have_centre = false;
    double centre = 0.0;
    for (size_t k = 0; k < boundaries.size(); k++) {
        double ax = boundaries[k].a.x, az = boundaries[k].a.z, bx = boundaries[k].b.x, bz = boundaries[k].b.z;
        double a_v = nx * (ax - sx) + nz * (az - sz);
        double b_v = nx * (bx - sx) + nz * (bz - sz);
        double a_u = (vx * (ax - sx) + vz * (az - sz)) / vv;
        double b_u = (vx * (bx - sx) + vz * (bz - sz)) / vv;
        if (a_u > b_u) {
            std::swap(a_v, b_v);
            std::swap(a_u, b_u);
        }
        double dist;
        if (b_u < 0.0) {
            dist = b_v;
        } else if (a_u > 1.0) {
            dist = a_v;
        } else {
            double den = b_u - a_u;
            double avc = a_v, bvc = b_v;
            if (std::fabs(den) > EPS) {
                if (a_u < 0.0) avc = a_v + (b_v - a_v) * (-a_u / den);
                if (b_u > 1.0) bvc = a_v + (b_v - a_v) * ((1.0 - a_u) / den);
            }
            double amag = std::fabs(avc), bmag = std::fabs(bvc);
            double abs_mag = amag > bmag ? bmag : amag;
            double sign_source = amag > bmag ? avc : bvc;
            dist = std::copysign(abs_mag, sign_source);
        }
        double abs_dist = std::fabs(dist);
        if (abs_dist < near_centre) {
            if (!have_centre) {
                centre = nx * (centroid.x - sx) + nz * (centroid.z - sz);
                have_centre = true;
            }
            dist -= centre;
        }
        (dist > 0.0 ? left : right).push_back({static_cast<int32_t>(k), abs_dist});
    }
    stable_sort_by_dist(left);
    stable_sort_by_dist(right);
}

double open_edge_clearance(const std::vector<Seg>& boundaries, const std::vector<Part>& left,
                           const std::vector<Part>& right, const std::vector<Trav>& traversable, int excluded_a,
                           int excluded_b, P2 start_mcp, P2 end_mcp, P2 centroid, double clearance_ceiling) {
    double sx = start_mcp.x, sz = start_mcp.z;
    double vx = end_mcp.x - sx, vz = end_mcp.z - sz;
    double vv = vx * vx + vz * vz;
    if (vv <= EPS) return clearance_ceiling;
    double mag = std::sqrt(vv);
    double nx = -vz / mag, nz = vx / mag;
    double centroid_param = nx * (centroid.x - sx) + nz * (centroid.z - sz);
    double near = vx * sx + vz * sz;
    double far = vx * end_mcp.x + vz * end_mcp.z;
    if (near > far) std::swap(near, far);
    double best = clearance_ceiling;
    double best_sq = best * best;
    for (int ti = 0; ti < static_cast<int>(traversable.size()); ti++) {
        if (ti == excluded_a || ti == excluded_b) continue;
        P2 a = traversable[ti].a, b = traversable[ti].b;
        double ad = nx * (a.x - sx) + nz * (a.z - sz);
        double bd = nx * (b.x - sx) + nz * (b.z - sz);
        bool a_right = ad < centroid_param;
        bool b_right = bd < centroid_param;
        if (a_right != b_right) continue;
        bool is_right = a_right;
        double a_signed = is_right ? -ad : ad;
        double b_signed = is_right ? -bd : bd;
        double trav_dist = b_signed < a_signed ? b_signed : a_signed;
        if (trav_dist > best) continue;
        const std::vector<Part>& opposing = is_right ? left : right;
        for (const Part& part : opposing) {
            if (trav_dist + part.dist > best) break;
            const Seg& be = boundaries[part.seg];
            Closest c = closest_2d(a, b, be.a, be.b);
            if (c.d2 > best_sq) continue;
            double param = vx * ((c.c1x + c.c2x) * 0.5) + vz * ((c.c1z + c.c2z) * 0.5);
            if (near < param && param < far) {
                best = std::sqrt(c.d2);
                best_sq = c.d2;
            }
        }
    }
    return best;
}

struct PairScratch {
    std::vector<Part> left, right;
};

double full_pair_clearance(const std::vector<Seg>& boundaries, const std::vector<Trav>& traversable, int i, int j,
                           P2 centroid, const Profile& profile, PairScratch& w) {
    const Trav& si = traversable[i];
    const Trav& sj = traversable[j];
    P2 start_mcp = si.p, end_mcp = sj.p;
    double ceiling = py_min(si.clearance, sj.clearance);
    double vx = end_mcp.x - start_mcp.x, vz = end_mcp.z - start_mcp.z;
    if (vx * vx + vz * vz <= EPS) return ceiling;
    partition_for_pair(boundaries, start_mcp, end_mcp, centroid, profile, w.left, w.right);
    double pair;
    if (!w.left.empty() && !w.right.empty()) {
        double near = vx * start_mcp.x + vz * start_mcp.z;
        double far = vx * end_mcp.x + vz * end_mcp.z;
        if (near > far) std::swap(near, far);
        double best_width = 2.0 * ceiling;
        double best_sq = best_width * best_width;
        for (const Part& l : w.left) {
            if (l.dist > best_width) break;
            const Seg& lbe = boundaries[l.seg];
            for (const Part& r : w.right) {
                if (l.dist + r.dist > best_width) break;
                const Seg& rbe = boundaries[r.seg];
                Closest c = closest_2d(lbe.a, lbe.b, rbe.a, rbe.b);
                if (c.d2 >= best_sq) continue;
                double param = vx * ((c.c1x + c.c2x) * 0.5) + vz * ((c.c1z + c.c2z) * 0.5);
                if (near < param && param < far) {
                    best_width = std::sqrt(c.d2);
                    best_sq = c.d2;
                }
            }
        }
        pair = py_min(ceiling, best_width * 0.5);
    } else {
        pair = ceiling;
    }
    return py_min(pair, open_edge_clearance(boundaries, w.left, w.right, traversable, i, j, start_mcp, end_mcp,
                                            centroid, pair));
}

inline int pair_offset(int a, int b) {
    if (a < b) std::swap(a, b);
    return (a * (a - 1) / 2) + b;
}

// ---- one face -----------------------------------------------------------------------------------------------------
struct FaceOut {
    std::vector<int32_t> mcp_edge;
    std::vector<uint8_t> mcp_value;  // interpolant, clearance per edge of mcp_edge
    std::vector<int32_t> vertex;
    std::vector<uint8_t> vertex_value;
    std::vector<uint8_t> pairs;
};

struct Worker {
    Scratch scratch;
    McpScratch mcp;
    PairScratch pair;
    std::vector<Seg> boundary;
    std::vector<Trav> traversable;
    std::vector<double> vertex_real;
};

void do_face(const Mesh& m, int fi, const Profile& profile, Worker& w, FaceOut& out) {
    gather(m, fi, profile.ceiling, w.boundary, w.scratch);
    const std::vector<int32_t>& edges = m.by_face[fi];
    // Stage A: MCP of each traversable edge, clearance of the face's vertices (dict order, last value)
    out.vertex.clear();
    w.vertex_real.clear();
    for (int32_t ei : edges) {
        int32_t v = m.start[ei];
        if (std::find(out.vertex.begin(), out.vertex.end(), v) == out.vertex.end()) {
            out.vertex.push_back(v);
            w.vertex_real.push_back(profile.bias);
        }
    }
    w.traversable.clear();
    for (int32_t ei : edges) {
        if (m.twin[ei] < 0) continue;
        P2 a = m.from[ei], b = m.to[ei];
        Mcp r = find_mcp(a, b, w.boundary, profile, w.mcp);
        out.mcp_edge.push_back(ei);
        out.mcp_value.push_back(static_cast<uint8_t>(Profile::quantize_interpolant(r.interpolant)));
        out.mcp_value.push_back(static_cast<uint8_t>(profile.quantize_mcp_clearance(r.clearance)));
        size_t at = std::find(out.vertex.begin(), out.vertex.end(), m.start[ei]) - out.vertex.begin();
        w.vertex_real[at] = r.vertex_clearance;
        P2 p{a.x + (b.x - a.x) * r.interpolant, a.z + (b.z - a.z) * r.interpolant};
        w.traversable.push_back({ei, a, b, p, r.clearance});
    }
    for (double value : w.vertex_real) out.vertex_value.push_back(static_cast<uint8_t>(profile.quantize_clearance(value)));

    // Stage B: edge pairs
    const int n = static_cast<int>(w.traversable.size());
    if (n < 2) return;
    std::vector<int> order(n);
    for (int k = 0; k < n; k++) {
        order[k] = k;
        if (std::isnan(w.traversable[k].clearance)) throw Stop("NaN to sort");
    }
    std::stable_sort(order.begin(), order.end(),
                     [&](int x, int y) { return w.traversable[x].clearance > w.traversable[y].clearance; });
    std::vector<double> pair_values(static_cast<size_t>(n) * (n - 1) / 2, 0.0);
    bool at_ceilings = true;
    std::vector<double> sx, sz;
    for (int32_t ei : edges) {
        sx.push_back(m.from[ei].x);
        sz.push_back(m.from[ei].z);
    }
    const double inv = 1.0 / static_cast<double>(edges.size());
    P2 centroid{py_sum(sx) * inv, py_sum(sz) * inv};
    const double float_eps = 1.1920928955078125e-7;
    auto mag_of = [](const Trav& t) {
        double vals[4] = {std::fabs(t.a.x), std::fabs(t.a.z), std::fabs(t.b.x), std::fabs(t.b.z)};
        double mx = vals[0];
        for (int k = 1; k < 4; k++)
            if (vals[k] > mx) mx = vals[k];
        return mx;
    };
    for (int iste = 1; iste < n; iste++) {
        int i = order[iste];
        const Trav& si = w.traversable[i];
        double start_clearance = si.clearance;
        double start_mag = mag_of(si);
        for (int jste = 0; jste < iste; jste++) {
            int j = order[jste];
            const Trav& sj = w.traversable[j];
            double ceiling = py_min(start_clearance, sj.clearance);
            bool found = false;
            double pair = 0.0;
            if (jste > 0 && at_ceilings) {
                pair = ceiling;
                found = true;
            }
            if (!found) {
                double end_mag = mag_of(sj);
                double eps = py_max(start_mag, end_mag) * float_eps * 6.0;
                double dmx = si.p.x - sj.p.x, dmz = si.p.z - sj.p.z;
                if (dmx * dmx + dmz * dmz <= eps * eps) {
                    pair = start_clearance;
                    found = true;
                }
            }
            if (!found) {
                for (int kste = 0; kste < jste; kste++) {
                    int k = order[kste];
                    double trans = py_min(pair_values[pair_offset(i, k)], pair_values[pair_offset(j, k)]);
                    if (ceiling <= trans * 1.01) {
                        pair = ceiling;
                        found = true;
                        break;
                    }
                }
            }
            if (!found) {
                pair = full_pair_clearance(w.boundary, w.traversable, i, j, centroid, profile, w.pair);
                if (pair * 1.01 < ceiling) at_ceilings = false;
            }
            pair_values[pair_offset(i, j)] = pair;
        }
    }
    for (double v : pair_values) out.pairs.push_back(static_cast<uint8_t>(profile.quantize_clearance(v)));
}

void copy_error(const char* what, char* error, int error_len) {
    if (error == nullptr || error_len <= 0) return;
    size_t n = std::strlen(what);
    if (n > static_cast<size_t>(error_len - 1)) n = static_cast<size_t>(error_len - 1);
    std::memcpy(error, what, n);
    error[n] = '\0';
}

}  // namespace

EXPORT int edf6_nav_clearance_abi() { return ABI_VERSION; }

// math.hypot of CPython 3.12, for the tests that compare it with Python's
EXPORT double edf6_nav_clearance_hypot(double x, double y) { return py_hypot(x, y); }

// Clearance of the faces `dirty` (ascending, each < nfaces) of one tile.
//   xz          2 per vertex: x, z
//   half        4 per half-edge: face, local edge, start vertex, twin half-edge (-1 for None); the end vertex is the
//               start of the next half-edge of the face, given in end[]
//   end         1 per half-edge
//   face_size   1 per face: its number of vertices
//   params      ceiling, bias, real_to_int (ClearanceProfile), (ceiling + 1e-6) ** 2
//   mcp_out     2 per half-edge, filled with 0 by the caller; vertex_out 1 per vertex, filled with 255
//   pair_offset ndirty + 1: where the pairs of each dirty face start in pair_out (capacity pair_capacity)
// Returns 0, or 1 with a message in `error` (the caller then runs the Python code).
EXPORT int edf6_nav_clearance(int nverts, const double* xz, int nhalf, const int32_t* half, const int32_t* end,
                              int nfaces, const int32_t* face_size, int ndirty, const int32_t* dirty,
                              const double* params, int threads, uint8_t* mcp_out, uint8_t* vertex_out,
                              int64_t* pair_offset_out, uint8_t* pair_out, int64_t pair_capacity, char* error,
                              int error_len) {
    try {
        Mesh m;
        m.nv = nverts;
        m.nh = nhalf;
        m.nf = nfaces;
        Profile profile{params[0], params[1], params[2], params[3]};
        m.face.resize(nhalf);
        m.start.resize(nhalf);
        m.twin.resize(nhalf);
        m.from.resize(nhalf);
        m.to.resize(nhalf);
        m.by_face.assign(nfaces, {});
        std::vector<int32_t> local(nhalf);
        for (int ei = 0; ei < nhalf; ei++) {
            int32_t f = half[4 * ei], st = half[4 * ei + 2], tw = half[4 * ei + 3], en = end[ei];
            if (f < 0 || f >= nfaces || st < 0 || st >= nverts || en < 0 || en >= nverts || tw < -1 || tw >= nhalf)
                throw Stop("index out of range");
            m.face[ei] = f;
            local[ei] = half[4 * ei + 1];
            m.start[ei] = st;
            m.twin[ei] = tw;
            m.from[ei] = {xz[2 * st], xz[2 * st + 1]};
            m.to[ei] = {xz[2 * en], xz[2 * en + 1]};
            m.by_face[f].push_back(ei);
        }
        for (int fi = 0; fi < nfaces; fi++) {
            auto& row = m.by_face[fi];
            std::stable_sort(row.begin(), row.end(), [&](int32_t x, int32_t y) { return local[x] < local[y]; });
            if (static_cast<int>(row.size()) != face_size[fi]) throw Stop("face half-edge coverage mismatch");
        }
        for (int k = 0; k < ndirty; k++) {
            if (dirty[k] < 0 || dirty[k] >= nfaces || (k > 0 && dirty[k] <= dirty[k - 1]))
                throw Stop("changed faces out of range or not ascending");
            if (m.by_face[dirty[k]].empty()) throw Stop("a face without edges");
        }
        build_walls(m, profile.ceiling);

        std::vector<FaceOut> out(ndirty);
        std::atomic<int> next{0};
        std::atomic<bool> failed{false};
        std::string failure;
        std::mutex failure_lock;
        auto run = [&]() {
            Worker w;
            for (;;) {
                if (failed.load()) return;
                int k = next.fetch_add(1);
                if (k >= ndirty) return;
                try {
                    do_face(m, dirty[k], profile, w, out[k]);
                } catch (const std::exception& e) {
                    std::lock_guard<std::mutex> hold(failure_lock);
                    if (!failed.exchange(true)) failure = e.what();
                    return;
                }
            }
        };
        int count = threads > 0 ? threads : static_cast<int>(std::thread::hardware_concurrency());
        if (count < 1) count = 1;
        if (count > ndirty) count = ndirty > 0 ? ndirty : 1;
        if (count == 1) {
            run();
        } else {
            std::vector<std::thread> pool;
            for (int k = 0; k < count; k++) pool.emplace_back(run);
            for (auto& t : pool) t.join();
        }
        if (failed.load()) throw Stop(failure);

        // In face order, as one pass leaves them: a later face overwrites a shared vertex.
        int64_t at = 0;
        for (int k = 0; k < ndirty; k++) {
            const FaceOut& f = out[k];
            for (size_t e = 0; e < f.mcp_edge.size(); e++) {
                mcp_out[2 * f.mcp_edge[e]] = f.mcp_value[2 * e];
                mcp_out[2 * f.mcp_edge[e] + 1] = f.mcp_value[2 * e + 1];
            }
            for (size_t v = 0; v < f.vertex.size(); v++) vertex_out[f.vertex[v]] = f.vertex_value[v];
            pair_offset_out[k] = at;
            if (at + static_cast<int64_t>(f.pairs.size()) > pair_capacity) throw Stop("pair buffer too small");
            if (!f.pairs.empty()) std::memcpy(pair_out + at, f.pairs.data(), f.pairs.size());
            at += static_cast<int64_t>(f.pairs.size());
        }
        pair_offset_out[ndirty] = at;
        return 0;
    } catch (const std::exception& e) {
        copy_error(e.what(), error, error_len);
        return 1;
    } catch (...) {
        copy_error("unknown failure", error, error_len);
        return 1;
    }
}
