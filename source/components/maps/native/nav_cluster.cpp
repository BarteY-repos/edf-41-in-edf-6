// Clusters of one fresh NAV tile (fresh_navmesh_cluster.py) in C++: the face centroids, the bounded searches, and the
// k-means of every component. A line-by-line port with the same binary32 operations in the same order; the Python code
// stays the reference and the fallback. Build with /fp:strict. Singleton merges and all checks stay in Python.
#include <cmath>
#include <cstdint>
#include <cstring>
#include <algorithm>
#include <new>
#include <unordered_map>
#include <vector>

namespace {
struct V { float x, y, z; };
inline V sub(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline float dot(V a, V b) {
    const float x = a.x * b.x, y = a.y * b.y, z = a.z * b.z;
    const float s = x + y;
    return s + z;
}
inline V cross(V a, V b) {
    const float a1 = a.y * b.z, a2 = a.z * b.y, b1 = a.z * b.x, b2 = a.x * b.z, c1 = a.x * b.y, c2 = a.y * b.x;
    return {a1 - a2, b1 - b2, c1 - c2};
}
inline float length(V v) {
    const float d = dot(v, v);
    return d > 0.0f ? std::sqrt(d) : 0.0f;
}
inline float dist(V a, V b) { return length(sub(b, a)); }
inline uint32_t bits(float f) { uint32_t u; std::memcpy(&u, &f, 4); return u; }

struct Node { int id; uint32_t key; };
struct Heap {  // _BoundedHeap
    std::vector<Node> a;
    void insert(int id, float cost) {
        const Node p{id, bits(cost)};
        a.push_back(p);
        size_t i = a.size() - 1;
        up(i, p);
    }
    void up(size_t i, Node p) {
        while (i > 0) {
            const size_t parent = (i - 1) / 2;
            if (a[parent].key <= p.key) break;
            a[i] = a[parent];
            i = parent;
        }
        a[i] = p;
    }
    int pop() {
        const int ret = a[0].id;
        const Node last = a.back();
        a.pop_back();
        if (!a.empty()) {
            a[0] = last;
            size_t i = 0;
            for (;;) {
                const size_t left = 2 * i + 1, right = left + 1;
                if (left >= a.size()) break;
                const size_t child = right >= a.size() || a[left].key <= a[right].key ? left : right;
                if (a[child].key >= a[i].key) break;
                std::swap(a[i], a[child]);
                i = child;
            }
        }
        return ret;
    }
    bool adjust(int id, float cost) {
        for (size_t i = 0; i < a.size(); ++i)
            if (a[i].id == id) { up(i, Node{id, bits(cost)}); return true; }
        return false;
    }
};

struct Prng {
    uint32_t state;
    int range(int start, int end) {
        const uint32_t size = uint32_t(end - start);
        for (;;) {
            state = 1664525u * state + 1013904223u;
            const uint32_t x = (state >> 24) | ((state >> 8) & 0xff00u) | ((state << 8) & 0xff0000u) | (state << 24);
            const uint32_t offset = x % size;
            if (x - offset <= 0xffffffffu - (size - 1)) return start + int(offset);
        }
    }
};
struct Entry { int face; float cost; };
}  // namespace

extern "C" __declspec(dllexport) int edf6_nav_cluster_abi() { return 1; }

// xyz: vertices as binary32; start[nf+1]: first half-edge of each face, whose vertices are corner[start..]; half-edge e
// runs from ea[e] to eb[e], twin_face[e] is the face across it or -1. region[region_start[r]..): the components.
// Out: cluster_of_face[nf], reps[nf] (n_reps used), iterations[nr], centroid[3*nf]. 0, or not 0: let Python do it.
extern "C" __declspec(dllexport) int edf6_nav_cluster(
    int nf, const float* xyz, const int32_t* start, const int32_t* corner, const int32_t* ea, const int32_t* eb,
    const int32_t* twin_face, int nr, const int32_t* region_start, const int32_t* region, int desired, int max_iterations,
    int state_capacity, int open_capacity, uint32_t seed, int32_t* cluster_of_face, int32_t* out_reps, int32_t* n_reps,
    int32_t* iterations, float* out_centroid) try {
    const auto vertex = [&](int i) { return V{xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]}; };
    std::vector<V> centre(nf), normal(nf);
    for (int f = 0; f < nf; ++f) {
        const int s = start[f], n = start[f + 1] - s;
        if (n < 3) return 1;
        V c{0, 0, 0}, m{0, 0, 0};
        for (int k = 0; k < n; ++k) { const V v = vertex(corner[s + k]); c = {c.x + v.x, c.y + v.y, c.z + v.z}; }
        const float exact = 1.0f / float(n);  // _deterministic_face_reciprocal: one ulp toward zero
        uint32_t raw = bits(exact) - 1;
        float inv;
        std::memcpy(&inv, &raw, 4);
        centre[f] = {c.x * inv, c.y * inv, c.z * inv};
        const V v0 = vertex(corner[s]);
        for (int k = 0; k < n; ++k) {
            const V q = cross(sub(vertex(corner[s + k]), v0), sub(vertex(corner[s + (k + 1) % n]), v0));
            m = {m.x + q.x, m.y + q.y, m.z + q.z};
        }
        const float len = length(m);
        if (len == 0.0f) normal[f] = {0, 0, 1};
        else { const float r = 1.0f / len; normal[f] = {m.x * r, m.y * r, m.z * r}; }
        const V g = centre[f], h = normal[f];
        if (!std::isfinite(g.x + g.y + g.z + h.x + h.y + h.z)) return 1;
        out_centroid[3 * f] = g.x; out_centroid[3 * f + 1] = g.y; out_centroid[3 * f + 2] = g.z;
        cluster_of_face[f] = -1;
    }
    const int ne = start[nf];
    std::vector<float> edge(ne, 0.0f);  // _portal_transition_cost with base 0
    for (int f = 0; f < nf; ++f)
        for (int e = start[f]; e < start[f + 1]; ++e) {
            const int o = twin_face[e];
            if (o < 0) continue;
            const V ca = centre[f], cb = centre[o], plane = cross(normal[f], sub(cb, ca));
            const float w = -dot(plane, ca);
            const V va = vertex(ea[e]), vb = vertex(eb[e]);
            const float da = dot(plane, va) + w, db = dot(plane, vb) + w;
            if (da > 0.0f || db < 0.0f) {
                const V p = da > 0.0f ? va : vb;
                const float d1 = dist(ca, p), d2 = dist(p, cb);
                edge[e] = d1 + d2;
            } else edge[e] = dist(ca, cb);
            if (!std::isfinite(edge[e])) return 1;
        }

    std::vector<size_t> row_start(size_t(nf) + 1, 0);
    std::vector<Entry> rows;
    std::vector<std::unordered_map<int, float>> extra(nf);  // the transposed writes of the Euclidean fallback
    std::vector<int> stamp(nf, -1), slot(nf, 0), group_of(nf, -1);
    std::vector<uint8_t> status(size_t(state_capacity) + 1);
    std::vector<float> cost(size_t(state_capacity) + 1);
    Prng prng{seed};
    Heap heap;
    int reps_total = 0;
    for (int r = 0; r < nr; ++r) {
        const int* reg = region + region_start[r];
        const int n = region_start[r + 1] - region_start[r];
        if (n <= 0) return 1;
        const int groups = (n + desired - 1) / desired;
        rows.clear();
        std::vector<size_t> first(size_t(n) + 1);
        for (int li = 0; li < n; ++li) {
            const int origin = reg[li];
            const size_t base_row = rows.size();
            first[li] = base_row;
            // slot k of this search is rows[base_row + k]: every touched face is written on first touch
            int touched = 1;
            stamp[origin] = origin; slot[origin] = 0; status[0] = 1; cost[0] = 0.0f;
            rows.push_back({origin, 0.0f});
            heap.a.clear();
            heap.insert(origin, 0.0f);
            while (!heap.a.empty() && int(heap.a.size()) < open_capacity && touched < state_capacity) {
                const int cur = heap.pop();
                const int cs = slot[cur];
                const float base = cost[cs];
                for (int e = start[cur]; e < start[cur + 1]; ++e) {
                    if (touched >= state_capacity) break;
                    const int o = twin_face[e];
                    if (o < 0) continue;
                    bool fresh = false;
                    if (stamp[o] != origin) {
                        stamp[o] = origin; slot[o] = touched; status[touched] = 0; cost[touched] = 0.0f;
                        rows.push_back({o, 0.0f});
                        ++touched;
                        fresh = true;
                    }
                    const int s = slot[o];
                    const float next = base + edge[e];
                    if (fresh || next < cost[s]) {
                        rows[base_row + s].cost = next;
                        cost[s] = next;
                        const bool open = status[s] == 1;
                        status[s] = 1;
                        if (!open) {
                            if (int(heap.a.size()) >= open_capacity) break;
                            heap.insert(o, next);
                        } else if (!heap.adjust(o, next)) return 1;
                    }
                }
                status[cs] = 2;
            }
        }
        first[n] = rows.size();
        std::vector<int> reps(reg, reg + n), local(n, -1);
        for (int i = 0; i < n - 1; ++i) std::swap(reps[i], reps[prng.range(i, n)]);
        reps.resize(groups);
        int used = 0;
        for (int it = 0; it < max_iterations; ++it) {
            used = it + 1;
            for (int g = 0; g < groups; ++g) group_of[reps[g]] = g;
            for (int li = 0; li < n; ++li) {
                const int node = reg[li];
                int assigned = group_of[node];
                if (assigned < 0) {
                    float best = 1.0e6f;
                    int best_rep = -1;
                    // Python walks the representatives by face id with "<": the least (cost, face id) wins
                    const auto offer = [&](int rep, float c) {
                        if (group_of[rep] < 0) return;
                        if (c < best || (best_rep >= 0 && c == best && rep < best_rep)) {
                            best = c; best_rep = rep; assigned = group_of[rep];
                        }
                    };
                    const auto& more = extra[node];
                    for (size_t k = first[li]; k < first[li + 1]; ++k)
                        if (more.empty() || !more.count(rows[k].face)) offer(rows[k].face, rows[k].cost);
                    for (const auto& kv : more) offer(kv.first, kv.second);
                    if (assigned < 0)
                        for (int g = 0; g < groups; ++g) {
                            const float d = dist(centre[reps[g]], centre[node]);
                            extra[reps[g]][node] = d;
                            if (d < best) { best = d; assigned = g; }
                        }
                    if (assigned < 0) return 1;
                }
                local[li] = assigned;
            }
            for (int g = 0; g < groups; ++g) group_of[reps[g]] = -1;
            std::vector<V> sum(groups, V{0, 0, 0});
            std::vector<int> size(groups, 0);
            for (int li = 0; li < n; ++li) {
                V& s = sum[local[li]];
                const V c = centre[reg[li]];
                s = {s.x + c.x, s.y + c.y, s.z + c.z};
                ++size[local[li]];
            }
            for (int g = 0; g < groups; ++g) {
                if (!size[g]) return 1;
                const float inv = 1.0f / float(size[g]);
                sum[g] = {sum[g].x * inv, sum[g].y * inv, sum[g].z * inv};
            }
            const std::vector<int> previous = reps;
            std::vector<float> nearest(groups, 3.402823466e+38f);
            for (int li = 0; li < n; ++li) {
                const int g = local[li];
                const float d = dist(sum[g], centre[reg[li]]);
                if (d < nearest[g]) { reps[g] = reg[li]; nearest[g] = d; }
            }
            if (reps == previous) break;
        }
        for (int li = 0; li < n; ++li) cluster_of_face[reg[li]] = local[li] + reps_total;
        for (int g = 0; g < groups; ++g) out_reps[reps_total + g] = reps[g];
        reps_total += groups;
        iterations[r] = used;
    }
    *n_reps = reps_total;
    return 0;
} catch (const std::bad_alloc&) { return 1; }
