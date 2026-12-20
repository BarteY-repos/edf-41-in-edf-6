"""Serialize the two Kasenjiki soccer-ball collision bodies from their original shapes."""
from math import isfinite, pi
import struct

from compact_collision import (
    CompoundChild, hk_half16_truncate, serialize_compound_shape, serialize_shape_properties,
)
from havok_packing import pack_compressed_mass_properties
from shape_metadata import F100Build, body_identity


ROOT_NAME = "sk_soccoerball.sk_soccoerball"
COMPOUND_NAME = "sk_soccoerball_hk.sk_soccoerball"
SOURCE_RADIUS = 0.10808593034744263
ORIGIN = (0.0, 0.0, 0.0)
MAJOR_AXIS = (0.0, 0.0, 0.0, 1.0)


def solid_sphere_mass(radius, center):
    """Mass properties of a sphere with the density and inertia factor measured in R221."""
    if not isfinite(radius) or radius <= 0.0:
        raise ValueError("Invalid sphere radius")
    volume = 4.0 / 3.0 * pi * radius ** 3
    mass = 1000.0 * volume
    inertia = 0.4 * mass * radius ** 2 * 1.5
    moments = (inertia, inertia, inertia)
    tensor = ((inertia, 0.0, 0.0), (0.0, inertia, 0.0), (0.0, 0.0, inertia))
    packed = pack_compressed_mass_properties(center, moments, MAJOR_AXIS, mass, volume)
    return F100Build(packed, center, tensor, moments, MAJOR_AXIS, mass, volume, 1000.0, 1.5,
                     False, "solid_sphere_analytic_r221")


def source_sphere(serializer, name, ordinal, shape):
    """Return local sphere geometry, preserving the original single-child translation."""
    translation = ORIGIN
    if name == COMPOUND_NAME:
        child, = shape.get("childInfo", ())
        wrapper = child["shape"]
        if shape.get("$class") != "hkpListShape" or wrapper.get("$class") != "hkpConvexTranslateShape":
            raise ValueError("Unexpected Kasenjiki translated soccer-ball shape")
        translation = tuple(float(x) for x in wrapper["translation"][:3])
        shape = wrapper["childShape"]["childShape"]
    elif name != ROOT_NAME:
        raise ValueError("Unqualified EDF4.1 sphere body")
    if (shape.get("$class") != "hkpSphereShape" or shape.get("radius") != SOURCE_RADIUS
            or shape.get("dispatchType") != 4 or shape.get("userData", 0) != 0
            or len(translation) != 3 or not all(isfinite(x) for x in translation)):
        raise ValueError("Kasenjiki soccer-ball shape differs from its original source")

    identity = body_identity(name, ordinal)
    f100 = solid_sphere_mass(SOURCE_RADIUS, ORIGIN)
    properties = serialize_shape_properties(serializer, mass_properties_raw=f100.raw, identity=identity)
    center_item = serializer.allocate_array("hkFloat3", 1, struct.pack("<3f", *ORIGIN))
    # Reflected hknpSphereShape layout and native static sphere dispatch/flags.
    raw = bytearray(52)
    struct.pack_into("<BBH", raw, 0, 1, 2, 0x11)
    struct.pack_into("<f", raw, 8, SOURCE_RADIUS)
    struct.pack_into("<II", raw, 20, properties.property_array, center_item)
    struct.pack_into("<H", raw, 48, hk_half16_truncate(0.165 * (2.0 * SOURCE_RADIUS)))
    leaf = serializer.allocate_object("hknpSphereShape", raw)
    if name == ROOT_NAME:
        return leaf, f100, "source-sphere"

    translated_mass = solid_sphere_mass(SOURCE_RADIUS, translation)
    compound = serialize_compound_shape(
        serializer, (CompoundChild(leaf, (ORIGIN,), SOURCE_RADIUS, translation=translation),),
        identity=identity, mass_properties_raw=translated_mass.raw,
    )
    return compound.shape, translated_mass, "source-sphere->translated-compound"
