// EDF4.1 SK material path using the EDF6 FieldRender resource ABI.
// Dedicated FMB mode 44 (the stock EDF6 vertex shader, this pixel shader) keeps the installed EDF6 shader paths intact.
cbuffer System : register(b0) {
    float4 systemRows[21];
};
cbuffer Field : register(b2) {
    float2 massSize : packoffset(c0.x);
    uint2 massCount : packoffset(c0.z);
    float2 massOrigin : packoffset(c1.x);
    float4 normalToWorld[3] : packoffset(c2);
};

SamplerState sourceSampler : register(s0);
Texture2DArray<float4> colors : register(t0);
Texture2DArray<float4> normalMaps : register(t1);
struct MassData { uint4 words[5]; };
StructuredBuffer<MassData> mass : register(t2);

static const uint vertexRecordCount = 545; // ceil(33 * 33 / 2)
static const uint missingTexture = 0xffffffff;

uint vertexWord(uint first, uint vertex, uint index) {
    uint word = (vertex & 1) * 10 + index;
    return mass[first + vertex / 2].words[word / 4][word % 4];
}

float layerWeight(uint first, uint vertex, uint layer) {
    uint packed = vertexWord(first, vertex, layer / 2);
    return f16tof32((packed >> (16 * (layer & 1))) & 0xffff);
}

float3 heightInputs(uint first, uint vertex) {
    MassData row = mass[first + vertex / 2];
    uint2 packed;
    if (vertex & 1) {
        packed = row.words[4].zw;
    } else {
        packed = row.words[2].xy;
    }
    return float3(f16tof32(packed.x & 0xffff), f16tof32(packed.x >> 16),
                  f16tof32(packed.y & 0xffff));
}

// F4B00 emits a UINT16 position for each source block vertex. Its normalized
// value is multiplied by the 64 m span in the original vertex shader.
float2 authoredXZ(uint2 local, float2 origin) {
    uint2 encoded = (local % 32) * 65535 / 32;
    float2 block = (massOrigin - origin) / 64.0;
    return origin + 64.0 * (block + (local / 32) + float2(encoded) / 65535.0);
}

uint vertexAt(uint2 cell) {
    return cell.y * 33 + cell.x;
}

uint2 vertexCell(uint vertex) {
    return uint2(vertex % 33, vertex / 33);
}

float3 triangleWeights(float2 rendered, float2 a, float2 b, float2 c) {
    float2 s = b - a, t = c - a, p = rendered - a;
    float denom = s.x * t.y - s.y * t.x;
    float wb = (p.x * t.y - p.y * t.x) / denom;
    float wc = (s.x * p.y - s.y * p.x) / denom;
    return float3(1 - wb - wc, wb, wc);
}

float2 uv(float3 p, float4 u, float4 v) {
    return float2(dot(p, u.xyz) + u.w, dot(p, v.xyz) + v.w);
}

float4 sampleSource(Texture2DArray<float4> array, uint slice, float3 p, float4 u, float4 v) {
    return array.Sample(sourceSampler, float3(uv(p, u, v), slice));
}

float3 vertexNormal(uint geometry, uint vertex) {
    MassData row = mass[geometry + vertex / 2];
    return asfloat((vertex & 1) ? row.words[3].xyz : row.words[1].xyz);
}

float3 sourceTangent(float2 xz, float3 height, float4 u, float4 v, float3 normal) {
    // EDF4.1 projects all three samples before subtracting them. For
    // projections aligned with a cliff, the rounded differences can have a
    // zero determinant even when the analytical derivative is nonzero.
    float3 centre = float3(xz.x, height.x, xz.y);
    float3 east = float3(xz.x + 4, height.y, xz.y);
    float3 south = float3(xz.x, height.z, xz.y + 4);
    precise float2 projectedCentre = uv(centre, u, v);
    precise float2 acrossEast = uv(east, u, v) - projectedCentre;
    precise float2 acrossSouth = uv(south, u, v) - projectedCentre;
    float3 alongX = float3(4, height.y - height.x, 0);
    float3 alongZ = float3(0, height.z - height.x, 4);
    precise float determinant = acrossEast.x * acrossSouth.y - acrossSouth.x * acrossEast.y;
    if (determinant == 0) return normal;
    return normalize((alongX * acrossSouth.y - alongZ * acrossEast.y) / determinant);
}

struct FieldOut {
    float4 albedo : SV_TARGET0;
    float4 emission : SV_TARGET1;
    float4 normal : SV_TARGET2;
    float4 surface : SV_TARGET3;
    float4 view : SV_TARGET4;
};

FieldOut main(float4 screen : SV_POSITION, float3 eye : EYE_VECTOR, float3 view : VIEW_POSITION,
              float3 geometryNormal : NORMAL, float3 position : LOCAL_POS) {
    uint gridRecords = massCount.x * massCount.y;
    uint recordCount, stride;
    mass.GetDimensions(recordCount, stride);
    uint4 header = mass[gridRecords].words[0];
    bool sourceData = recordCount > gridRecords && header.x == 0x534b3431 && (header.y == 1 || header.y == 2);
    if (!sourceData) discard;

    float3 origin = asfloat(uint3(header.w, mass[gridRecords].words[1].xy));
    float3 localPosition = position - origin;
    uint3 vertices;
    float3 alpha;
    { // Full-detail stock VS. Recover triangle IDs from the authored grid.

        uint2 cell = (uint2)clamp(floor((position.xz - massOrigin) / massSize), 0, 31);
        float2 next = authoredXZ(cell + 1, origin.xz);
        cell = min(cell + uint2(position.xz >= next), 31);
        float2 p0 = authoredXZ(cell, origin.xz);
        float2 p1 = authoredXZ(cell + 1, origin.xz);
        float2 f = saturate((position.xz - p0) / (p1 - p0));
        uint2 va = cell, vb = cell + uint2(1, 0), vc = cell + uint2(0, 1);
        alpha = float3(1 - f.x - f.y, f.x, f.y);
        if (f.x + f.y > 1) {
            va += 1;
            alpha = float3(f.x + f.y - 1, 1 - f.y, 1 - f.x);
        }
        vertices = uint3(vertexAt(va), vertexAt(vb), vertexAt(vc));
    }

    uint firstVertex = gridRecords + 1;
    float3 ha = heightInputs(firstVertex, vertices.x);
    float3 hb = heightInputs(firstVertex, vertices.y);
    float3 hc = heightInputs(firstVertex, vertices.z);
    float3 camera = float3(systemRows[4].w, systemRows[5].w, systemRows[6].w);
    float2 xa = authoredXZ(vertexCell(vertices.x), origin.xz);
    float2 xb = authoredXZ(vertexCell(vertices.y), origin.xz);
    float2 xc = authoredXZ(vertexCell(vertices.z), origin.xz);
    float viewDistance = dot(alpha, float3(distance(camera, float3(xa.x, ha.x + origin.y, xa.y)),
                                           distance(camera, float3(xb.x, hb.x + origin.y, xb.y)),
                                           distance(camera, float3(xc.x, hc.x + origin.y, xc.y))));

    uint firstMaterial = firstVertex + vertexRecordCount;
    uint geometry = firstMaterial + 2 * header.z;
    float3 na = geometryNormal, nb = geometryNormal, nc = geometryNormal;
    if (header.y == 2) {
        na = vertexNormal(geometry, vertices.x);
        nb = vertexNormal(geometry, vertices.y);
        nc = vertexNormal(geometry, vertices.z);
    }
    float weightSum = 0;
    float3 albedo = 0;
    float3 lightingNormal = 0;
    [loop] for (uint layer = 0; layer < header.z; ++layer) {
        float3 cornerWeight = float3(layerWeight(firstVertex, vertices.x, layer),
                                     layerWeight(firstVertex, vertices.y, layer),
                                     layerWeight(firstVertex, vertices.z, layer));
        float weight = dot(alpha, cornerWeight);
        MassData a = mass[firstMaterial + layer * 2];
        MassData b = mass[firstMaterial + layer * 2 + 1];
        uint3 slices = b.words[1].xyz;
        float3 albedoLayer = sampleSource(colors, slices.x, localPosition,
                                           asfloat(a.words[0]), asfloat(a.words[1])).rgb;
        if (slices.y != missingTexture) {
            albedoLayer *= sampleSource(colors, slices.y, localPosition,
                                        asfloat(a.words[2]), asfloat(a.words[3])).rgb;
        }
        float3 layerNormal = geometryNormal;
        if (slices.z != missingTexture) {
            float4 normalU = asfloat(a.words[4]);
            float4 normalV = asfloat(b.words[0]);
            float4 texel = sampleSource(normalMaps, slices.z, localPosition, normalU, normalV);
            float2 xy = float2(2 * texel.r * texel.a - 1, 2 * texel.g - 1);
            float z = sqrt(max(1 - dot(xy, xy), 0.00001));
            float3 ta = sourceTangent(xa - origin.xz, ha, normalU, normalV, na);
            float3 tb = sourceTangent(xb - origin.xz, hb, normalU, normalV, nb);
            float3 tc = sourceTangent(xc - origin.xz, hc, normalU, normalV, nc);
            float3 tangent = alpha.x * ta + alpha.y * tb + alpha.z * tc;
            float3 bump = normalize(z * geometryNormal + xy.x * tangent - xy.y * cross(geometryNormal, tangent));
            layerNormal = lerp(bump, geometryNormal, saturate(viewDistance * normalU.x - 30));
        }
        if (weight > 0 && weightSum < 0.9998) {
            weightSum += weight;
            albedo = lerp(albedo, albedoLayer, weight / weightSum);
            lightingNormal += layerNormal * weight;
        }
    }
    lightingNormal = normalize(lightingNormal);

    FieldOut result;
    result.albedo = float4(albedo, 1);
    result.emission = float4(0, 0, 0, 1);
    result.normal = float4(dot(lightingNormal, normalToWorld[0].xyz),
                           dot(lightingNormal, normalToWorld[1].xyz),
                           dot(lightingNormal, normalToWorld[2].xyz), 1);
    result.surface = float4(0, 0.980133, 0, 1);
    result.view = float4(view, asint(systemRows[20].w));
    return result;
}
