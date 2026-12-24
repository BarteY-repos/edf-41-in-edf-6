# ============================================================================
# convert_asm_to_angelscript.py  —  EDF5 BVM-decompiled ASM -> EDF6 AC
#
# Maintained legacy-derived transpiler engine. Historical assumptions are subordinate
# to ai_context/canonical/formats/MISSION_BVM_AC.md and the r2 audit.
# Originally rewritten per AI_Implementation_Plan.md and the Conversion Manual
# (Conversion_Manual_2026-07-17.md).  Emits the native EDF6 thread-model
# shell (internal_Initialize / __EventData / game_event wrappers) as used by
# the verified reference scripts (e.g. M203), following AsCommon.h.
#
# Pipeline phases implemented:
#   Phase 1: two-pass parser; named wrappers resolved to location_* bodies.
#   Phase 2: full base-opcode set (neg/pop/pushtop/inc/store/rel frames,
#            test*/jmpf/jmpne) + missing cuscall opcodes.
#   Phase 4: known helper recognition (AsCommon.h-provided functions).
#   Phase 5: stack-slot `store` resolution against the `name` table.
#   Phase 3: best-effort structured control flow (if/else, run-once guards).
# ============================================================================

import sys
import re
import os
import hashlib
from dataclasses import dataclass, field, replace

# ----------------------------------------------------------------------------
# Resource path normalization
# ----------------------------------------------------------------------------

# EDF6 resource paths are case-sensitive.  EDF5 ASM strings often carry
# "app:/Object/..." with wrong filename casing (Giantspider01 vs GiantSpider01).
# Lowercase the app:/ prefix and fix known mis-cased filenames to the exact
# spellings present in the native EDF6 vocabulary.
OBJECT_CASE_FIXES = {
    "Giantspider01.sgo": "GiantSpider01.sgo",
    "Giantant01.sgo":    "GiantAnt01.sgo",
}

def voice_cue(literal: str) -> str:
    """EDF 4.1 marks the speaker's voice letter in a cue name with %s, EDF 6 with * (EDF.dll 0x5DABF0)."""
    return literal.replace("%s", "*")


def normalize_path(p):
    """Normalize each asset path without destroying EDF5's list delimiter.

    Source friend-group native 1013 accepts a single semicolon-separated
    model string. Normalizing it as one filename used to fix only its first
    ``app:/Object/`` prefix and only its last filename's known-case alias.
    The original list remains one argument for CreateFriendGroup; each entry
    must nevertheless have the same casing as an individual asset path.
    """
    quoted = p.startswith('"') and p.endswith('"')
    raw = p[1:-1] if quoted else p

    def one(path):
        if path.startswith("app:/") and "Object/" in path:
            path = path.replace("app:/Object/", "app:/object/", 1)
        if path.startswith("app:/object/"):
            leaf = path.rsplit("/", 1)[-1]
            if leaf in OBJECT_CASE_FIXES:
                path = path[: -len(leaf)] + OBJECT_CASE_FIXES[leaf]
        return path

    normalized = ';'.join(one(path) for path in raw.split(';'))
    return f'"{normalized}"' if quoted else normalized


# The EDF5 Main() source has its own Preload / PreloadMap operations.  The
# generated EDF6 loading shell must execute those before WaitPreload, even if
# an asset is not an .sgo (native animations, models, effects, etc.).  Merely
# re-discovering .sgo string literals in event bodies cannot replace them.
_MAIN_PRELOAD_CALL = re.compile(r'^\s*(PreloadMap|Preload)\(', re.I)
_MAIN_PRELOAD = re.compile(
    r'^\s*(PreloadMap|Preload)\(\s*"(app:/[^"\r\n]+)"\s*,', re.I)


def plan_main_loading(main_lines, generated, wrappers):
    """(preload statements, Main usercode) for the existing EDF6 load shell.

    Retain each explicit source preload, including its original non-.sgo
    resource path and call arguments.  Auto-discovered resource preloads are
    supplemental only; do not emit a second call for a path Main already
    loads. All source preloads run within BeginLoading/WaitPreload, before the
    mission creates actors and fires events.
    """
    source_preloads = []
    usercode = []
    source_keys = set()
    for line in main_lines:
        if _MAIN_PRELOAD_CALL.match(line):
            source_preloads.append(line)
            literal = _MAIN_PRELOAD.match(line)
            if literal:
                source_keys.add((literal.group(1).lower(), literal.group(2).lower()))
        else:
            usercode.append(line)

    auto = []
    seen = set(source_keys)

    def add(kind, path, statement):
        key = (kind.lower(), path.lower())
        if key not in seen:
            seen.add(key)
            auto.append(statement)

    for line in usercode:
        # Only the source cuscall0/100 `Map(...)` selects the gameplay map.
        # A different helper whose name merely ends in Map must not become
        # the preload authority or be reordered ahead of mission setup.
        map_match = re.match(r'^\s*Map\(\s*("app:/[^"]+"),\s*("[^"]+")\s*\)', line)
        if map_match:
            add('PreloadMap', map_match.group(1).strip('"'),
                f'    PreloadMap({map_match.group(1)}, {map_match.group(2)}, -1);')
            break

    for path in ('app:/ui/UiResourceGroup_InMission.sgo',
                 'app:/ui/UiResourceGroup_MissionCleared.sgo',
                 'app:/ui/UiResourceGroup_MissionFailed.sgo'):
        add('Preload', path, f'    Preload("{path}", -1);')

    all_script_text = "\n".join("\n".join(lines) for lines in generated.values())
    # Source 1013 follower groups may pass a semicolon-separated list of SGO
    # paths as ONE runtime argument. That string must remain intact in the
    # CreateFriendGroup call, but is NOT a valid single Preload resource name.
    # Each individual resource has to be loaded before WaitPreload.
    for literal in re.findall(r'"([^"\r\n]+)"', all_script_text):
        for part in literal.split(';'):
            path = part.strip()
            if (re.fullmatch(r'app:/[^";\r\n]+\.sgo', path, re.I)
                    and 'ui/' not in path.lower()):
                add('Preload', path, f'    Preload("{path}", -1);')

    if 'CruiseAndRespawn' in wrappers:
        add('Preload', 'app:/object/e508_carrier.sgo',
            '    Preload("app:/object/e508_carrier.sgo", -1);')

    return source_preloads + auto, usercode

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

# Recognized EDF5 helper wrappers and their EDF6 equivalents.
#   (emitted_name, arg_count)  - arg_count taken from wrapper signature
#   None                        - emit nothing (covered by the EDF6 shell)
KNOWN_HELPERS = {
    "Voice2":                     ("Voice2", 2),
    "RadioBegin":                 ("RadioBegin", 0),
    "RadioEnd":                   ("RadioEnd", 0),
    "RadioVoice":                 ("RadioVoice", 2),
    "WaitAiMoveEnd":              ("WaitAiMoveEnd", 1),
    "SetUndergroundSoundReverve": ("SetUndergroundSoundReverve", 0),
    "MissionClear":               ("MissionClear_EDF5", 0),
    "FinalMissionClear":          ("FinalMissionClear_EDF5", 0),
    "MissionEscapeClear":         ("MissionEscapeClear_EDF5", 0),
    "MissionClear_Common":        ("MissionClear_Common", "special_clear_common"),
    "MissionGameOverEvent":       ("MissionGameOverEvent", 0),
    "SceneEffect_Snow":           ("SceneEffect_Snow", 4),
    "SceneEffect_Rain":           ("SceneEffect_Rain", 6),
    "SceneEffect_RainEx":         ("SceneEffect_RainEx", 7),
    "SceneEffect_FugitiveDust":   ("SceneEffect_FugitiveDust", 6),
    "SceneEffect_Fog":            ("SceneEffect_Fog", "special_fog4"),
    # Covered by the EDF6 loading shell / AsCommon init - emit nothing.
    "EconomyMode":                None,
    "InitializeCommon":           None,
}

# Helpers whose invocation marks an event as the mission end/clear event.
CLEAR_HELPER_NAMES = {
    "MissionClear", "FinalMissionClear", "MissionEscapeClear",
    "MissionClear_Common", "MissionGameOverEvent",
}

# Helpers implemented by app:/Mission/AsCommon.h - never emit their bodies
# or forward declarations (would duplicate the header's definitions).
ASCOMMON_PROVIDED = {
    "Voice2", "RadioBegin", "RadioEnd", "RadioVoice", "WaitAiMoveEnd",
    "SetUndergroundSoundReverve", "MissionClear", "FinalMissionClear",
    "MissionEscapeClear", "MissionClear_Common", "MissionGameOverEvent",
    "SceneEffect_Snow", "SceneEffect_Rain", "SceneEffect_RainEx",
    "SceneEffect_FugitiveDust", "SceneEffect_Fog",
}

# Wrappers whose call sites are skipped (covered by the generated shell):
# never transpile or emit their bodies either.
NEVER_EMIT = ASCOMMON_PROVIDED | {"EconomyMode", "InitializeCommon"}

# A small number of source wrappers are ordinary mission helpers with return
# values, not void event functions.  Their native EDF6 forms are emitted
# explicitly so a call cannot lose its arguments or return object.
SPECIAL_RETURNING_HELPERS = {"CruiseAndRespawn"}

# EDF5 difficulty literal -> EDF6 constant (manual section 11.1)
DIFFICULTY_CONST = {
    "0": "MISSION_DIFFICULTY_EASY",
    "1": "MISSION_DIFFICULTY_NORMAL",
    "2": "MISSION_DIFFICULTY_HARD",
    "3": "MISSION_DIFFICULTY_HARDEST",
    "4": "MISSION_DIFFICULTY_INFERNO",
}

# Globals provided by AsCommon.h - never declare these.
ASCOMMON_GLOBALS = {
    "g_sergent", "g_sergent_follower1", "g_sergent_follower2",
    "g_sergent_follower3", "g_grimreaper", "g_spriggan", "g_colonel",
    "g_lieutenant", "g_professor", "g_corporal", "g_soldiers",
}


# ----------------------------------------------------------------------------
# ASM parsing (Phase 1)
# ----------------------------------------------------------------------------

@dataclass
class StackValue:
    """Typed value flowing through the ASM operand stack."""

    t: str
    k: str = "val"
    source_line: object = None
    confidence: str = "inferred"
    pending_expr: bool = False


def cvtstore_result_value(target_name, value, source_line):
    """Return the value that EDF5 cvtstore leaves on the VM stack.

    cvtstore stores ``value`` into ``target_name`` and leaves the *stored
    value*, not the original source expression, on the operand stack.  Reusing
    the target lvalue is essential for side-effecting expressions: otherwise a
    following store can execute a constructor twice.
    """
    return StackValue(target_name, value.k, source_line,
                      confidence=value.confidence, pending_expr=False)


@dataclass
class EventFactor:
    """One source event factor plus the CFG predicate under which it executes.

    EDF5 registers an event first and may add factors conditionally afterwards.
    The predicate therefore belongs to the factor, not to the event registration.
    """

    expr: str
    guard: str = ""


@dataclass
class EventRegistration:
    """Source-backed RegisterEvent data and the factors that follow it.

    ``guard`` is the source CFG predicate under which RegisterEvent itself
    executes.  It is distinct from each factor guard: source BVM may either
    guard the whole registration (M045 shape) or register unconditionally and
    only guard factors afterwards (M065 shape).
    """

    target: str
    delay: str
    multi: str
    owner: str
    source_line: object = None
    source: str = ""
    factors: list = field(default_factory=list)
    guard: str = ""
    is_end: bool = False


def source_event_is_async(multi):
    """Read the actual EDF5 BVM decompiler numeric ABI for RegisterEvent.

    Four-byte push operands are printed as e.g. ``1.0f``, not a Python
    ``float`` literal.  The event-state wrapper and the registered EDF6 event
    must agree on multi==1; numeric prefixes (such as 1.5) are not valid 1.
    """
    try:
        return float(str(multi).strip().rstrip("fF")) == 1.0
    except (TypeError, ValueError):
        return False
    id: int = 0


@dataclass
class ConversionDiagnostic:
    """A source-located conversion issue included in the mission report."""

    severity: str
    kind: str
    function: str
    source_line: object
    message: str
    source: str = ""
    emitted: str = ""


class Inst:
    __slots__ = ("mnemonic", "operand", "comment", "raw", "line_no")

    def __init__(self, mnemonic, operand, comment, raw, line_no=None):
        self.mnemonic = mnemonic
        self.operand = operand
        self.comment = comment
        self.raw = raw
        self.line_no = line_no

    def __repr__(self):
        return f"<{self.mnemonic} {self.operand}>"


def strip_comment(line):
    """Remove // comments without breaking quoted strings."""
    out = []
    in_str = False
    i = 0
    while i < len(line):
        c = line[i]
        if c == '"':
            in_str = not in_str
            out.append(c)
        elif not in_str and c == "/" and i + 1 < len(line) and line[i + 1] == "/":
            return "".join(out), line[i + 2:].strip()
        else:
            out.append(c)
        i += 1
    return "".join(out), ""


def parse_asm(text):
    """Parse the decompiled ASM.

    Returns (names, blocks) where
      names  : {absolute_id_str: symbol}
      blocks : ordered list of {"label": str, "sig": str, "instrs": [Inst]}
    """
    names = {}
    blocks = []
    current = None

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        code, comment = strip_comment(raw_line)
        code = code.strip()
        if not code:
            continue

        # name table entry:  name symbol  (id lives in the stripped comment)
        if code.startswith("name "):
            sym = code[5:].strip()
            m = re.search(r"-?\d+", comment)
            if m and sym:
                names[m.group(0)] = sym
            continue

        # label line:  "Mission::Mission:" / "location_0 :" / "Voice2:  /- (..)"
        m = re.match(r"^([A-Za-z_][\w:]*)\s*:\s*(.*)$", code)
        if m and not code.split()[0] in ("push", "pushstr"):
            label, rest = m.group(1), m.group(2).strip()
            current = {"label": label, "sig": rest, "instrs": []}
            blocks.append(current)
            continue

        # instruction line:  "<hexbyte> <mnemonic> [operand]"
        parts = code.split(None, 2)
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{2}", parts[0]):
            mnemonic = parts[1]
            operand = parts[2].strip() if len(parts) > 2 else ""
            inst = Inst(mnemonic, operand, comment, code, line_no)
            if current is not None:
                current["instrs"].append(inst)
            continue
        # Fallback: mnemonic without opcode byte
        parts = code.split(None, 1)
        if parts:
            inst = Inst(parts[0], parts[1].strip() if len(parts) > 1 else "", comment, code, line_no)
            if current is not None:
                current["instrs"].append(inst)

    return names, blocks


def collect_global_initializers(text, names):
    """Recover the simple source-BVM global initializer preamble.

    Decompiled EDF5 mission BVMs place global slot initialization before the
    first executable label.  parse_asm() intentionally discards those
    instructions because they do not belong to a function block, which used to
    lose scalar defaults such as M091_3 BEGARUTA_LEVEL=1.0.

    Shipping141 census shows this preamble uses only push/neg/itof/or/storeabs
    plus exit; evaluate those literal-only operations exactly and fail conservative on
    anything else.  Return source values keyed by named global;
    callers decide whether the target AngelScript type is scalar or Object.
    """
    stack = []
    out = {}
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        code, _comment = strip_comment(raw_line)
        code = code.strip()
        if not code or code.startswith("name "):
            continue
        # EDF5 wraps the initializer instructions in Mission::Mission:.
        # The executable function graph begins at location_0, so preserve the
        # constructor label and stop only when the first location block starts.
        if re.match(r"^location_0\s*:", code):
            break
        if re.match(r"^[A-Za-z_][\w:]*\s*:", code):
            continue
        parts = code.split(None, 2)
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{2}", parts[0]):
            mn = parts[1]
            op = parts[2].strip() if len(parts) > 2 else ""
        else:
            parts = code.split(None, 1)
            if not parts:
                continue
            mn = parts[0]
            op = parts[1].strip() if len(parts) > 1 else ""
        if mn == "push":
            tok = op.split()[0] if op else "0"
            stack.append(StackValue(tok, literal_kind(tok), line_no,
                                    confidence="source-global-init"))
        elif mn == "pushstr":
            stack.append(StackValue(normalize_path(op.strip()), "str", line_no,
                                    confidence="source-global-init"))
        elif mn == "neg":
            v = pop_val(stack, source_line=line_no)
            t = v.t.strip()
            if re.fullmatch(r"[-+]?\d+", t):
                t = str(-int(t))
            elif re.fullmatch(r"[-+]?(?:\d+\.\d*|\d*\.\d+)(?:[fF])?", t):
                num = t.rstrip("fF")
                t = ("-" + num if not num.startswith("-") else num[1:]) + "f"
            else:
                t = f"(-{t})"
            stack.append(StackValue(t, v.k, line_no,
                                    confidence="source-global-init"))
        elif mn == "itof":
            v = pop_val(stack, source_line=line_no)
            t = v.t.strip()
            if re.fullmatch(r"[-+]?\d+", t):
                t = f"{int(t)}.0f"
            else:
                t = f"float({t})"
            stack.append(StackValue(t, "float", line_no,
                                    confidence="source-global-init"))
        elif mn == "or":
            rhs = pop_val(stack, source_line=line_no)
            lhs = pop_val(stack, source_line=line_no)
            lt, rt = lhs.t.strip(), rhs.t.strip()
            if re.fullmatch(r"[-+]?\d+", lt) and re.fullmatch(r"[-+]?\d+", rt):
                t = str(int(lt) | int(rt))
            else:
                # Constructor preamble OR is only promoted when both operands are
                # source literals.  Keep symbolic form for diagnostics/type evidence
                # but do not guess non-constant VM semantics.
                t = f"({lt} | {rt})"
            stack.append(StackValue(t, "int", line_no,
                                    confidence="source-global-init"))
        elif mn == "ftoi":
            v = pop_val(stack, source_line=line_no)
            stack.append(StackValue(f"int({v.t})", "int", line_no,
                                    confidence="source-global-init"))
        elif mn == "storeabs":
            vid = op.split()[0] if op else ""
            val = pop_val(stack, source_line=line_no)
            name = names.get(vid)
            if name and not name.endswith("___Counter") and name not in ASCOMMON_GLOBALS:
                out[name] = val
        elif mn == "pop":
            pop_val(stack, source_line=line_no)
        else:
            # Unknown preamble semantics must not be guessed.  Clear transient
            # stack state but retain already-proven earlier initializers.
            stack.clear()
    return out


def seed_global_initializer_kinds(ctx, initializers):
    """Use unambiguous source initializer kinds as type evidence.

    Float/string initializers cannot be legacy Object handles.  Integer slots
    are intentionally *not* seeded because EDF5 uses integer-sized storage for
    both handles and scalars; their final type must come from target consumers.
    """
    for name, value in initializers.items():
        if value.k in ("float", "str"):
            existing = ctx.symbol_kinds.get(name)
            if existing in (None, "val", "obj"):
                ctx.symbol_kinds[name] = value.k
            elif existing != value.k:
                merged = merge_kind(existing, value.k)
                ctx.symbol_kinds[name] = value.k if merged == "unknown" else merged


def promote_integer_initializer_flags(ctx, generated, initializers):
    """Promote ambiguous integer-backed globals when generated uses prove scalar state.

    EDF5 stores both Object handles and integer state in integer-sized RAS slots,
    so a source ``storeabs 0`` alone is never enough to call a global ``int``.
    The legacy post-fixup already had a conservative, runtime-proven discriminator:
    an ``Object X`` with at least one later assignment, every assignment an integer
    literal, and no ``X.method(...)`` use is an integer flag/counter rather than an
    Object handle.  Apply the same evidence before declaration rendering so the
    exact source initializer can be preserved instead of being lost before fixups.
    """
    body = "\n".join(line for lines in generated.values() for line in lines)
    promoted = []
    for name, init in initializers.items():
        if init.k != "int" or name.endswith("___Counter"):
            continue
        existing = ctx.symbol_kinds.get(name)
        if existing not in (None, "val", "obj"):
            continue
        if re.search(r"\b" + re.escape(name) + r"\.\w+\(", body):
            continue
        assigns = re.findall(r"\b" + re.escape(name) + r"\s*=(?!=)\s*([^;]+);", body)
        if not assigns:
            continue
        if not all(re.fullmatch(r"\s*-?\d+\s*", rhs) for rhs in assigns):
            continue
        ctx.symbol_kinds[name] = "int"
        promoted.append(name)
    return promoted


def resolve_wrappers(blocks):
    """Map named wrapper labels to their target location_* block.

    Returns (wrappers, loc_to_wrapper) where
      wrappers       : {wrapper_name: target_location_label}
      loc_to_wrapper : {location_label: wrapper_name}
    """
    wrappers = {}
    loc_to_wrapper = {}
    for blk in blocks:
        label = blk["label"]
        if label.startswith("location_") or label == "Mission::Mission":
            continue
        for inst in blk["instrs"]:
            if inst.mnemonic == "call":
                target = inst.operand.split()[0] if inst.operand else ""
                if target.startswith("location_"):
                    wrappers[label] = target
                    loc_to_wrapper[target] = label
                break
    return wrappers, loc_to_wrapper


def parse_wrapper_signature(text):
    """Parse decompiler wrapper signature text such as
    ``/- (int, string)`` or ``/- int(int, float)``.

    EDF5 uses ``int`` for both scalar integers and object handles, so the
    returned source types are only ABI/arity evidence.  Target AngelScript
    kinds are inferred from real call sites before final code generation.
    """
    text = (text or "").strip()
    m = re.fullmatch(r"/-\s*(?:(\w+)\s*)?\(([^)]*)\)", text)
    if not m:
        return None
    return_type = m.group(1) or "void"
    raw_params = m.group(2).strip()
    params = [] if not raw_params else [part.strip() for part in raw_params.split(",")]
    return {"return_source_type": return_type, "param_source_types": params}


def collect_wrapper_signatures(blocks, wrappers):
    by_label = {blk["label"]: blk for blk in blocks}
    result = {}
    for name in wrappers:
        blk = by_label.get(name)
        parsed = parse_wrapper_signature(blk.get("sig", "") if blk else "")
        if parsed is not None:
            result[name] = parsed
    return result


def source_type_kind(source_type):
    return {
        "float": "float",
        "string": "str",
        "bool": "bool",
        "int": "int",
    }.get(source_type, "val")


def kind_to_as_type(kind):
    return {
        "obj": "Object",
        "object_group": "ObjectGroup",
        "ui": "UI",
        "str": "string",
        "float": "float",
        "bool": "bool",
        "int": "int",
    }.get(kind, "int")


def merge_parameter_kind(source_type, observed):
    """Choose a target parameter kind from ABI type + real caller values.

    The critical migration is EDF5 ``int`` object handles -> EDF6 ``Object``.
    Scalar 0/1 parameters deliberately remain ``int`` unless stronger caller
    evidence says otherwise; boolean target APIs are already lowered through
    ``to_bool_expr`` and therefore preserve semantics without guessing.
    """
    fallback = source_type_kind(source_type)
    kinds = [value.k for value in observed if value.k not in ("val", "unknown")]
    if "obj" in kinds:
        return "obj"
    if "object_group" in kinds:
        return "object_group"
    if "ui" in kinds:
        return "ui"
    if fallback == "str" or "str" in kinds:
        return "str"
    if fallback == "float" or "float" in kinds:
        return "float"
    if fallback == "bool" or "bool" in kinds:
        return "bool"
    return fallback


def infer_wrapper_parameter_specs(wrapper_sigs, call_args):
    specs = {}
    for name, sig in wrapper_sigs.items():
        params = sig["param_source_types"]
        calls = call_args.get(name, [])
        out = []
        for index, source_type in enumerate(params):
            observed = [call[index] for call in calls if index < len(call)]
            kind = merge_parameter_kind(source_type, observed)
            out.append({
                "name": f"arg_{index + 1}",
                "source_type": source_type,
                "kind": kind,
                "as_type": kind_to_as_type(kind),
            })
        specs[name] = out
    return specs


def infer_wrapper_return_kind(name, sig, items, parameter_specs, epilogue_labels):
    """Infer the target kind of a source return value conservatively.

    Current corpus has two value-returning mission helpers. CruiseAndRespawn
    remains a separately verified special helper.  For generic functions (the
    observed case is _SetupBarrier), a terminal ``loadrel`` of a parameter
    slot inherits that parameter's target kind; literal returns keep their
    literal kind.
    """
    if sig.get("return_source_type") == "void":
        return None
    candidates = []
    for index, (kind, value) in enumerate(items):
        if kind != "inst" or value.mnemonic != "jmp":
            continue
        target = value.operand.split()[0] if value.operand else ""
        if target not in epilogue_labels:
            continue
        j = index - 1
        while j >= 0 and items[j][0] != "inst":
            j -= 1
        if j < 0:
            continue
        prev = items[j][1]
        if prev.mnemonic in ("loadrel", "pushrel"):
            slot = prev.operand.split()[0]
            try:
                slot_num = int(slot, 16) if slot.startswith("0x") else int(slot)
            except ValueError:
                slot_num = -1
            if 1 <= slot_num <= len(parameter_specs):
                candidates.append(parameter_specs[slot_num - 1]["kind"] )
        elif prev.mnemonic == "pushstr":
            candidates.append("str")
        elif prev.mnemonic == "push":
            token = prev.operand.split()[0] if prev.operand else "0"
            candidates.append(literal_kind(token))
    useful = [k for k in candidates if k not in ("val", "unknown")]
    if "obj" in useful:
        return "obj"
    if "float" in useful:
        return "float"
    if "str" in useful:
        return "str"
    if "bool" in useful:
        return "bool"
    return source_type_kind(sig.get("return_source_type", "int"))


def block_index(blocks):
    return {blk["label"]: i for i, blk in enumerate(blocks)}


def is_epilogue(blk):
    """Epilogue block: loadrel 0x00 followed by addrel (return trampoline)."""
    ins = blk["instrs"]
    return (len(ins) >= 2 and ins[0].mnemonic == "loadrel"
            and ins[0].operand.split()[0] == "0x00"
            and ins[1].mnemonic == "addrel")


def function_region(blocks, idx_map, entry_label, wrapper_labels):
    """Flatten a function body: entry block plus following continuation
    blocks, stopping at the next epilogue block (start of the next
    function's trampoline), the next named wrapper, or end of file.

    Returns a flat list of items: ("label", name) / ("inst", Inst).
    """
    items = []
    start = idx_map.get(entry_label)
    if start is None:
        return items
    first = True
    for blk in blocks[start:]:
        label = blk["label"]
        if not first and (is_epilogue(blk) or label in wrapper_labels
                          or label == "Mission::Mission"):
            break
        first = False
        items.append(("label", blk["label"]))
        for inst in blk["instrs"]:
            items.append(("inst", inst))
    return items


# ----------------------------------------------------------------------------
# Event pre-pass
# ----------------------------------------------------------------------------

def collect_events(regions, loc_to_wrapper):
    """Scan every function region for RegisterEvent (cuscall0 2).

    regions: ordered list of (func_name, items).
    Returns source-backed EventRegistration objects and a set of function names
    that are clear/end handlers.
    """
    # Which wrapper locations belong to clear helpers?
    clear_locs = set()
    for loc, wrapper in loc_to_wrapper.items():
        if wrapper in CLEAR_HELPER_NAMES:
            clear_locs.add(loc)

    # Functions whose body calls a clear helper are end handlers.
    end_funcs = set()
    for func_name, items in regions:
        for kind, val in items:
            if kind == "inst" and val.mnemonic == "call":
                target = val.operand.split()[0] if val.operand else ""
                if target in clear_locs:
                    end_funcs.add(func_name)

    events = []
    for func_name, items in regions:
        for i, (kind, val) in enumerate(items):
            if kind != "inst" or val.mnemonic != "cuscall0":
                continue
            if val.operand.split()[:1] != ["2"]:
                continue
            # Walk back through the up-to-3 pushes: target, delay, multi.
            # Binary-confirmed in EDF5.exe and EDF6/EDF.dll: multi==1 means
            # all ready registrations may execute; other values select one.
            # EDF6 AngelScript EVENT_TYPE_ASYNC/SYNC implements the same
            # scheduler policy, so lowering is ASYNC iff multi == 1.
            pushed = []
            j = i - 1
            while j >= 0 and len(pushed) < 3:
                k2, v2 = items[j]
                if k2 == "inst" and v2.mnemonic in ("push", "pushstr"):
                    pushed.append(v2)
                elif k2 == "inst":
                    break
                j -= 1
            pushed.reverse()
            target = None
            delay = "0"
            multi = "0"
            value_pushes = []
            for p in pushed:
                if p.mnemonic == "pushstr":
                    target = p.operand.strip().strip('"')
                else:
                    value_pushes.append(p.operand.split()[0])
            if target is None:
                continue
            if value_pushes:
                delay = value_pushes[0]
            if len(value_pushes) > 1:
                multi = value_pushes[1]
            events.append(EventRegistration(
                target=target,
                delay=delay,
                multi=multi,
                owner=func_name,
                source_line=val.line_no,
                source=val.raw,
                is_end=target in end_funcs,
            ))
    return events, end_funcs


# ----------------------------------------------------------------------------
# Body transpiler (Phases 2, 3, 5)
# ----------------------------------------------------------------------------

class Ctx:
    """Shared mutable transpiler state."""

    def __init__(self, names, wrappers, loc_to_wrapper, blocks, idx_map, epilogue_labels,
                 wrapper_sigs=None, wrapper_param_specs=None, wrapper_return_kinds=None,
                 mission_id=None):
        self.names = names
        self.wrappers = wrappers
        self.loc_to_wrapper = loc_to_wrapper
        self.blocks = blocks
        self.idx_map = idx_map
        self.epilogue_labels = epilogue_labels
        self.wrapper_sigs = wrapper_sigs or {}
        self.wrapper_param_specs = wrapper_param_specs or {}
        self.wrapper_return_kinds = wrapper_return_kinds or {}
        self.function_call_args = {}
        self.global_decls = []          # ordered declarations
        self.declared = set()
        self.symbol_kinds = {}
        self.counters = set()           # Func_N___Counter globals in use
        # Source VM counter-scaffold metadata per function.
        # ENABLED=1 executes only at threshold N; ENABLED=0 is repeatable.
        self.counter_guards = {}
        self.used_flags = []
        self.pending_plain_funcs = []   # unrecognized wrappers that got called
        self.emitted_plain_funcs = set()
        self.diagnostics = []
        self.omission_counts = {}
        self.mission_id = mission_id
        self.mission_compat_state = {}
        # Consumer-derived target ABI evidence for relative locals.  Keyed by
        # (function name, emitted local name), because EDF5 reuses relative
        # slot numbers independently in every function.
        self.local_use_kinds = {}


def add_diagnostic(ctx, severity, kind, function, source, message,
                   source_line=None, emitted=""):
    """Record one source-located issue without hiding it in generated code."""
    diagnostic = ConversionDiagnostic(
        severity=severity,
        kind=kind,
        function=function,
        source_line=source_line,
        message=message,
        source=source,
        emitted=emitted,
    )
    ctx.diagnostics.append(diagnostic)
    ctx.omission_counts[kind] = ctx.omission_counts.get(kind, 0) + 1
    return diagnostic


def expression_kind(text):
    """Infer a declaration kind from a known EDF6 return expression."""
    if text.startswith(("GetTeamObjectCount(", "GetGroupObjectCount(",
                        "GetPartsObjectCount(",
                        "PlayerCount(", "GetPlayerSoldierType(",
                        "GetDifficulty(")):
        return "int"
    if text.startswith(("GetAiTacticsMode(", "IsAiMoveEnd(")):
        return "bool"
    if text == "AddGroupObjectEnd()" or "CreateFriendGroup(" in text:
        return "object_group"
    if text.startswith(("CreateUi(", "CreateUI_File(", "CreateUiElement(",
                        "CreateLytUiElement(")):
        return "ui"
    if text.startswith("Dialog_Notification("):
        return "ui"
    if text.startswith("GetTalkers("):
        return "talkers"
    # EDF5 opcode 2200 returns the created leader Object.  The authoritative
    # EDF5_NEW_SCRIPT ports use the global SetDropBoatCrew(...) helper; retain
    # recognition of the historical method form only for compatibility audits.
    if text.startswith("SetDropBoatCrew(") or ".DropBoat_SetCrew(" in text:
        return "obj"
    if re.search(r"(?:Create|Get|Follower\s*\()", text):
        return "obj"
    return "val"


def declare_global(ctx, var_name, val_text):
    value_kind = expression_kind(val_text)
    if var_name in ASCOMMON_GLOBALS:
        return
    if var_name.endswith("___Counter"):
        return

    # Do not let a later weak producer overwrite stronger source/consumer type
    # evidence. In particular, shipping BVM constructors encode float gameplay
    # levels/intervals explicitly; a subsequent integer-looking VM store must
    # not collapse those globals back to int.
    existing = ctx.symbol_kinds.get(var_name)
    merged = merge_kind(existing, value_kind) if existing else value_kind
    if merged == "unknown":
        # Preserve an already-proven non-generic kind on incompatible weak
        # evidence; downstream ABI gates will still expose a real conflict.
        merged = existing if existing not in (None, "val", "obj") else value_kind
    ctx.symbol_kinds[var_name] = merged

    if var_name in ctx.declared:
        return
    ctx.declared.add(var_name)
    type_names = {
        "object_group": "ObjectGroup",
        "ui": "UI",
        "talkers": "Talkers",
        "obj": "Object",
        "int": "int",
        "float": "float",
        "bool": "bool",
        "str": "string",
    }
    obj_type = type_names.get(merged, "Object")
    ctx.global_decls.append(f"{obj_type} {var_name};")


def sym_for_id(ctx, vid):
    return ctx.names.get(vid, f"var_{vid}")


def resolve_global(ctx, vid):
    """Resolve a non-relative store through the complete absolute name table."""
    return ctx.names.get(vid, f"var_{vid}")


def literal_kind(token):
    token = token.strip()
    if token in ("true", "false", "True", "False"):
        return "bool"
    if re.fullmatch(r"-?\d+\.\d+(?:[fF])?", token):
        return "float"
    if re.fullmatch(r"-?\d+", token):
        return "int"
    return "val"


def merge_kind(existing, incoming):
    """Merge abstract stack kinds without silently turning objects into ints."""
    if not existing or existing == "val":
        return incoming
    if not incoming or incoming == "val" or existing == incoming:
        return existing
    if {existing, incoming} <= {"int", "bool"}:
        return "int"
    if {existing, incoming} <= {"int", "float"}:
        return "float"
    return "unknown"


def mark_symbol_kind(ctx, text, kind):
    """Record use-site type evidence for a bare named global.

    EDF5 stores both object handles and scalar/group IDs in integer slots.
    Read-only absolute globals have no assignment expression from which to infer
    their target AngelScript type, so consumers with a binary-confirmed scalar
    contract must be allowed to refine the default Object assumption.
    """
    name = (text or "").strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        return
    existing = ctx.symbol_kinds.get(name)
    if existing in (None, "val", "obj"):
        ctx.symbol_kinds[name] = kind
    elif existing != kind:
        ctx.symbol_kinds[name] = merge_kind(existing, kind)


def mark_value_kind(ctx, function, value, kind):
    """Propagate a target ABI consumer type back to a bare source value.

    EDF5 BVM stores handles and scalar IDs in the same VM-sized slots.  A call
    signature can therefore be stronger evidence than the producer's generic
    slot type.  Keep local evidence function-scoped and global evidence in the
    existing symbol table.
    """
    if value is None:
        return
    text = value.t.strip() if isinstance(value, StackValue) else str(value).strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", text):
        return
    if text.startswith("loc_"):
        key = (function, text)
        prev = ctx.local_use_kinds.get(key)
        merged = merge_kind(prev, kind)
        ctx.local_use_kinds[key] = kind if merged == "unknown" else merged
    else:
        mark_symbol_kind(ctx, text, kind)


def pop_val(stack, default="0", source_line=None):
    if stack:
        return stack.pop()
    return StackValue(default, literal_kind(default), source_line,
                      confidence="default")


def diff_const(text):
    """Map a bare difficulty literal to its constant when standalone."""
    return DIFFICULTY_CONST.get(text.strip(), text)


def build_cmp(a, b, op):
    """Build a comparison expression, mapping target semantic types.

    EDF5 object handles are integer IDs; the common ``handle >= 0`` validity
    test cannot be emitted as an arithmetic comparison once the handle becomes
    an EDF6 ``Object``.  Preserve the source predicate with IsValidity().
    """
    at, bt = a.t, b.t
    # EDF5 BVM commonly represents booleans as integer 0/1.  Once a query is
    # lowered to a real EDF6 AngelScript bool, preserve comparisons by mapping
    # the opposite literal into the bool domain rather than relying on an
    # implicit int<->bool conversion (AngelScript rejects that conversion).
    if a.k == "bool" and b.k == "int" and bt.strip() in ("0", "1"):
        bt = "true" if bt.strip() == "1" else "false"
    if b.k == "bool" and a.k == "int" and at.strip() in ("0", "1"):
        at = "true" if at.strip() == "1" else "false"
    if a.k == "obj" and bt.strip() == "0" and op == ">=":
        return f"({at}.IsValidity() == true)"
    if b.k == "obj" and at.strip() == "0" and op == "<=":
        return f"({bt}.IsValidity() == true)"
    if "GetDifficulty()" in at and re.fullmatch(r"\d+", bt.strip()):
        bt = diff_const(bt)
    if "GetDifficulty()" in bt and re.fullmatch(r"\d+", at.strip()):
        at = diff_const(at)
    return f"({at} {op} {bt})"


def to_bool(sv):
    """Render a StackValue as a bool expression (AngelScript needs real bools)."""
    t = sv.t.strip()
    if sv.k == "bool":
        return t
    if t in ("1", "1.0", "1.0f", "true", "True"):
        return "true"
    if t in ("0", "0.0", "0.0f", "false", "False"):
        return "false"
    return f"({t} != 0)"


GUARD_RE = ("loadabs", "pushtop", "inc", "storeabs", "pop",
            "push", "loadabs", "push", "testne", "testnand")


FRAME_MNEMONICS = ("subrel", "addrel")


def match_counter_guard(items, start):
    """Detect the EDF5 compiler's per-function invocation counter scaffold.

    Canonical shape (after an optional entry label/local-frame prologue)::

        loadabs C; pushtop; inc; storeabs C; pop;
        push ENABLED; loadabs C; push THRESHOLD; testne; testnand;
        jmpf BODY; jmp EPILOGUE

    ``ENABLED=1`` means execute only on invocation ``THRESHOLD``.
    ``ENABLED=0`` disables the threshold gate and the body is repeatable.

    Returns ``(counter_id, enabled, threshold, consumed_item_index)`` where
    ``consumed_item_index`` is the first item after the terminal jmp (normally
    the BODY label), or ``(None, None, None, 0)`` when the pattern is absent.
    """
    s = start
    # function_region includes the entry label; skip it plus local-frame setup
    # before matching the VM scaffold.
    while s < len(items):
        kind, val = items[s]
        if kind == "label":
            s += 1
            continue
        if kind == "inst" and (
                val.mnemonic in FRAME_MNEMONICS
                or (val.mnemonic in ("storerel", "loadrel")
                    and val.operand.split()[0] == "0x00")):
            s += 1
            continue
        break

    seq = []
    seq_indices = []
    i = s
    while i < len(items) and len(seq) < 12:
        kind, val = items[i]
        if kind == "inst":
            seq.append(val)
            seq_indices.append(i)
        elif kind == "label":
            # A label inside the 12-instruction scaffold means it is not the
            # canonical counter guard.
            return None, None, None, 0
        i += 1
    if len(seq) < 12:
        return None, None, None, 0
    if tuple(x.mnemonic for x in seq[:10]) != GUARD_RE:
        return None, None, None, 0
    c1 = seq[0].operand.split()[0]
    c2 = seq[3].operand.split()[0]
    c3 = seq[6].operand.split()[0]
    if not (c1 == c2 == c3):
        return None, None, None, 0
    if seq[10].mnemonic not in ("jmpf", "jmpt") or seq[11].mnemonic != "jmp":
        return None, None, None, 0
    enabled_tok = seq[5].operand.split()[0] if seq[5].operand else ""
    threshold_tok = seq[7].operand.split()[0] if seq[7].operand else ""
    if not re.fullmatch(r"-?\d+", enabled_tok) or not re.fullmatch(r"-?\d+", threshold_tok):
        return None, None, None, 0
    enabled = int(enabled_tok)
    threshold = int(threshold_tok)
    return c1, enabled, threshold, seq_indices[11] + 1


def transpile_body(ctx, func_name, items, events_by_owner, event_name_for_target,
                   function_params=None, return_kind=None):
    """Transpile one function region into AC body lines.

    ``function_params`` seeds the EDF5 VM argument stack in source push order.
    The function prologue's descending storerel sequence then binds those
    arguments to its relative slots exactly as the source VM does.
    """
    out = []
    function_params = function_params or []
    stack = [StackValue(param["name"], param["kind"], None)
             for param in function_params]
    blocks = []         # open structured blocks: {"kind","end"}
    used_locals = set() # rel-frame locals referenced in this body
    local_assigns = {}  # vid -> list of typed assigned values
    local_kinds = {}    # vid -> merged kind inferred from stores
    local_names = {}    # vid -> current typed AngelScript local name
    local_decl_kinds = {}  # emitted local name -> kind

    # EDF5_OLD_SCRIPT compiler-idiom audit (canonical shipping141): after accounting
    # for explicit storerel writes and pushrel->dynamic-store destinations, only
    # M012 Func_3 and M047 Func_3 contain a relative slot that is read but never
    # explicitly written.  Both independent EDF5_NEW_SCRIPT ports bind that slot
    # to the immediately preceding Object-returning constructor result.
    #
    # Keep the repair source-structural rather than mission-named: identify such
    # truly read-only relative slots here, then allow only an Object result to
    # establish an alias.  If no such result exists, normal unresolved-local
    # behavior remains and later ABI validation can fail closed.
    rel_loads = set()
    rel_writes = set()
    for _kind, _value in items:
        if _kind != "inst":
            continue
        _mn = _value.mnemonic
        _op = _value.operand.split()[0] if _value.operand else ""
        if _op == "0x00":
            continue
        if _mn == "loadrel":
            rel_loads.add(_op)
        elif _mn in ("storerel", "pushrel"):
            # pushrel is the compiler's address-producing form used as the
            # destination beneath a later dynamic store.  Such a slot is not
            # read-only even if there is no textual storerel for it.
            rel_writes.add(_op)
    readonly_rel_slots = rel_loads - rel_writes
    readonly_rel_aliases = {}

    registration_state = {
        "events": events_by_owner.get(func_name, []),
        "index": 0,
        "current": None,
        "pending_factors": [],
        # Predicates that must remain true after a structured early-return.
        # Event factors are buffered and emitted later, so without carrying
        # these path predicates their source branch semantics are lost.
        "continuation_guards": [],
    }
    dead = False
    suppress_return = False
    indent = 1

    def local_assignment_name(vid, value):
        """Version a relative slot when the source reuses it with another type."""
        base = f"loc_{vid}"
        incoming = value.k
        current = local_names.get(vid, base)
        previous = local_kinds.get(vid)
        numeric = {"int", "float", "bool"}
        conflicts = (
            previous not in (None, "val", "unknown")
            and incoming not in (None, "val", "unknown")
            and previous != incoming
            and not {previous, incoming} <= numeric
        )
        if conflicts:
            suffix = {
                "object_group": "group",
                "ui": "ui",
                "obj": "obj",
                "str": "string",
            }.get(incoming, incoming)
            candidate = f"{base}_{suffix}"
            index = 2
            while candidate in local_decl_kinds and local_decl_kinds[candidate] != incoming:
                candidate = f"{base}_{suffix}{index}"
                index += 1
            current = candidate
            local_names[vid] = current
        merged = merge_kind(previous, incoming)
        local_kinds[vid] = incoming if merged == "unknown" else merged
        local_decl_kinds[current] = local_kinds[vid]
        local_assigns.setdefault(current, []).append(value)
        used_locals.add(vid)
        return current

    # Track which cuscall0-2 occurrences we have consumed (by item index)
    def ind():
        return "    " * (indent + len(blocks))

    def close_blocks_to(label, force=False):
        nonlocal indent
        while blocks and blocks[-1]["end"] == label:
            blocks.pop()
            out.append(ind() + "}")

    def emit_return():
        if return_kind is None:
            # Event/usercode functions are void and wrapped in thread-sync code.
            # Do not synthesize early returns that would bypass sync barriers.
            return
        if not stack:
            add_diagnostic(
                ctx, "error", "call", func_name, "",
                "value-returning wrapper reaches epilogue with an empty VM stack")
            out.append(ind() + "return 0;")
            return
        value = pop_val(stack)
        out.append(ind() + f"return {value.t};")

    def flush_pending():
        """Emit a pending create-expression as a statement when it was
        never consumed by a store/pop (statement-context call)."""
        pending = []
        while stack and stack[-1].pending_expr:
            pending.append(stack.pop())
        for pe in reversed(pending):
            out.append(ind() + f"{pe.t};")

    i = 0
    n = len(items)
    label_positions = {
        val: index
        for index, (kind, val) in enumerate(items)
        if kind == "label"
    }
    # Strict counted-loop recognizer. EDF5 BVM lowers simple counted loops as:
    #   header: loadrel L; push LIMIT; jmpne BODY; jmp EXIT
    #   increment: loadrel L; pushtop; inc; storerel L; pop; jmp HEADER
    #   body: ...; jmp INCREMENT
    # The increment block is physically laid out before the body, so generic
    # single-pass block flattening cannot preserve the loop without recognizing
    # this compiler pattern. Keep the recognizer deliberately strict.
    item_blocks = {}
    current_label = None
    for item_index, (item_kind, item_value) in enumerate(items):
        if item_kind == "label":
            current_label = item_value
            item_blocks[current_label] = {"label_index": item_index, "insts": []}
        elif current_label is not None:
            item_blocks[current_label]["insts"].append((item_index, item_value))

    counted_loops = {}
    for header, block in item_blocks.items():
        hins = block["insts"]
        if len(hins) != 4:
            continue
        if [iv.mnemonic for _, iv in hins] != ["loadrel", "push", "jmpne", "jmp"]:
            continue
        local_id = hins[0][1].operand.split()[0]
        limit = hins[1][1].operand.split()[0]
        body_label = hins[2][1].operand.split()[0]
        exit_label = hins[3][1].operand.split()[0]
        body_block = item_blocks.get(body_label)
        if not body_block or not body_block["insts"]:
            continue
        body_last_index, body_last = body_block["insts"][-1]
        if body_last.mnemonic != "jmp":
            continue
        increment_label = body_last.operand.split()[0]
        inc_block = item_blocks.get(increment_label)
        if not inc_block:
            continue
        iins = inc_block["insts"]
        if [iv.mnemonic for _, iv in iins] != [
                "loadrel", "pushtop", "inc", "storerel", "pop", "jmp"]:
            continue
        if (iins[0][1].operand.split()[0] != local_id
                or iins[3][1].operand.split()[0] != local_id
                or iins[-1][1].operand.split()[0] != header):
            continue
        if exit_label not in item_blocks:
            continue
        counted_loops[header] = {
            "local_id": local_id,
            "limit": limit,
            "body_label": body_label,
            "body_index": body_block["label_index"],
            "increment_label": increment_label,
            "exit_label": exit_label,
            "body_backedge_index": body_last_index,
        }

    # Strict backward-layout switch/dispatch recognizer. Some EDF5 BVM
    # switches place case bodies BEFORE the comparison ladder:
    #
    #   <selector expression>; jmp DISPATCH
    #   CASE_A: ...; jmp MERGE
    #   CASE_B: ...; jmp MERGE
    #   DEFAULT: ...; jmp MERGE
    #   DISPATCH:
    #       pushtop; push K; jmpne NEXT; pop; jmp CASE_A
    #       ...
    #   FINAL: pop; jmp DEFAULT
    #   MERGE:
    #
    # Generic single-pass lowering otherwise emits every case body before it
    # reaches the ladder. Recognize only the compiler-generated straight-line
    # form and lower it as a real switch. Anything more complex is left to the
    # normal CFG path and therefore remains fail-closed/diagnostic.
    dispatch_switches = {}
    supported_dispatch_case_mnemonics = {
        "push", "pushstr", "pushrel", "load", "loadabs", "loadrel",
        "pushtop", "pop", "store", "storeabs", "storerel", "cvtstore",
        "cuscall0", "cuscall1", "cuscall2", "cuscall3", "jmp",
    }

    def _build_dispatch_switch(dispatch_label):
        chain = []
        seen = set()
        current = dispatch_label
        while True:
            if current in seen:
                return None
            seen.add(current)
            block = item_blocks.get(current)
            if not block:
                return None
            ins = block["insts"]
            mnems = [iv.mnemonic for _, iv in ins]
            if mnems == ["pushtop", "push", "jmpne", "pop", "jmp"]:
                const = ins[1][1].operand.split()[0]
                next_label = ins[2][1].operand.split()[0]
                case_label = ins[4][1].operand.split()[0]
                chain.append((const, case_label))
                current = next_label
                continue
            if mnems == ["pop", "jmp"]:
                default_label = ins[1][1].operand.split()[0]
                default_is_empty_fallthrough = False
                final_dispatch_label = current
                break
            # EDF5 compiler variant used by missions such as M039: after the
            # final failed comparison the selector is popped and execution
            # falls straight into the common merge. The default case is thus
            # intentionally empty; baseline/default values were established
            # before the selector dispatch.
            if mnems == ["pop"]:
                last_inst_index = block["insts"][-1][0]
                next_label = None
                for k in range(last_inst_index + 1, len(items)):
                    if items[k][0] == "label":
                        next_label = items[k][1]
                        break
                    if items[k][0] == "inst":
                        return None
                if next_label is None:
                    return None
                default_label = None
                default_fallthrough_merge = next_label
                default_is_empty_fallthrough = True
                final_dispatch_label = current
                break
            return None
        if not chain:
            return None
        case_labels = []
        for _, label in chain:
            if label not in case_labels:
                case_labels.append(label)
        # The final dispatch block also has a second empty-default form used
        # by missions such as M034_5: ``pop; jmp MERGE``.  At this point MERGE
        # is not known yet, so derive it from the explicit case bodies first.
        # If the nominal default target equals that common merge, the default
        # body is empty and must not be treated as another case block.
        explicit_case_labels = list(case_labels)
        merge = None
        for label in explicit_case_labels:
            block = item_blocks.get(label)
            if not block or not block["insts"]:
                return None
            insts = block["insts"]
            for _, iv in insts:
                if iv.mnemonic not in supported_dispatch_case_mnemonics:
                    return None
                if iv.mnemonic.startswith("jmp") and iv.mnemonic != "jmp":
                    return None
                if iv.mnemonic.startswith("cuscall"):
                    # Verified backward-layout dispatch bodies in the combined
                    # EDF5 + EDF4.1 corpus use a small set of straight-line
                    # cuscall0 operations. Keep this whitelist explicit rather
                    # than generalizing arbitrary custom calls inside cases.
                    if not (iv.mnemonic == "cuscall0"
                            and iv.operand.split()[0] in {"20", "2000", "2100", "2101", "3102"}):
                        return None
            jmps = [iv.operand.split()[0] for _, iv in insts if iv.mnemonic == "jmp"]
            if not jmps or len(set(jmps)) != 1:
                return None
            if merge is None:
                merge = jmps[0]
            elif merge != jmps[0]:
                return None
            # Once a merge jump is reached, only duplicate merge jumps are
            # accepted. No hidden executable tail is allowed.
            first_jmp = next((j for j, (_, iv) in enumerate(insts)
                              if iv.mnemonic == "jmp"), None)
            if first_jmp is None:
                return None
            if any(iv.mnemonic != "jmp" or iv.operand.split()[0] != merge
                   for _, iv in insts[first_jmp:]):
                return None
        if default_is_empty_fallthrough:
            if merge is None:
                return None
            if default_fallthrough_merge != merge:
                return None
        elif default_label is not None:
            if merge is None:
                return None
            if default_label == merge:
                default_label = None
                default_is_empty_fallthrough = True
            else:
                # A real default body must obey the same strict straight-line
                # case contract and end at the already established merge.
                block = item_blocks.get(default_label)
                if not block or not block["insts"]:
                    return None
                insts = block["insts"]
                for _, iv in insts:
                    if iv.mnemonic not in supported_dispatch_case_mnemonics:
                        return None
                    if iv.mnemonic.startswith("jmp") and iv.mnemonic != "jmp":
                        return None
                    if iv.mnemonic.startswith("cuscall"):
                        if not (iv.mnemonic == "cuscall0"
                                and iv.operand.split()[0] in {"20", "2000", "2100", "2101", "3102"}):
                            return None
                jmps = [iv.operand.split()[0] for _, iv in insts if iv.mnemonic == "jmp"]
                if not jmps or len(set(jmps)) != 1 or jmps[0] != merge:
                    return None
                first_jmp = next((j for j, (_, iv) in enumerate(insts)
                                  if iv.mnemonic == "jmp"), None)
                if first_jmp is None:
                    return None
                if any(iv.mnemonic != "jmp" or iv.operand.split()[0] != merge
                       for _, iv in insts[first_jmp:]):
                    return None
                case_labels.append(default_label)
        if merge not in item_blocks:
            return None
        dispatch_index = item_blocks[dispatch_label]["label_index"]
        case_indices = [item_blocks[label]["label_index"] for label in case_labels]
        predecessors = []
        for item_index, (kind, value) in enumerate(items):
            if (kind == "inst" and value.mnemonic == "jmp"
                    and value.operand.split()[0] == dispatch_label
                    and item_index < min(case_indices)):
                predecessors.append(item_index)
        if len(predecessors) != 1:
            return None
        pred_index = predecessors[0]
        if not (pred_index < min(case_indices) < dispatch_index
                < label_positions[merge]):
            return None
        # Require every dispatch chain label to be physically between the
        # first dispatch label and the merge; this rejects unrelated jump
        # tables sharing labels by accident.
        for label in seen:
            pos = label_positions.get(label)
            if pos is None or not (dispatch_index <= pos < label_positions[merge]):
                return None
        return {
            "dispatch_label": dispatch_label,
            "pred_index": pred_index,
            "cases": chain,
            "default": default_label,
            "default_is_empty_fallthrough": default_is_empty_fallthrough,
            "merge": merge,
            "case_labels": case_labels,
            "final_dispatch": final_dispatch_label,
        }

    for dispatch_label, block in item_blocks.items():
        ins = block["insts"]
        if [iv.mnemonic for _, iv in ins] != [
                "pushtop", "push", "jmpne", "pop", "jmp"]:
            continue
        sw = _build_dispatch_switch(dispatch_label)
        if sw is not None:
            dispatch_switches[sw["pred_index"]] = sw

    def emit_dispatch_case(case_label, body_prefix):
        """Emit one verified straight-line switch case body.

        The detector above guarantees that this block contains no control flow
        except one or more final jumps to the common merge. Keep a separate VM
        stack for the case body: the dispatch selector itself has already been
        consumed by the switch.
        """
        case_stack = []
        block = item_blocks[case_label]

        def cind():
            return body_prefix

        for item_index, iv in block["insts"]:
            mn2 = iv.mnemonic
            op2 = iv.operand
            if mn2 == "jmp":
                continue
            if mn2 == "push":
                tok = op2.split()[0] if op2 else "0"
                case_stack.append(StackValue(tok, literal_kind(tok), iv.line_no))
            elif mn2 == "pushstr":
                case_stack.append(StackValue(normalize_path(op2.strip()), "str", iv.line_no))
            elif mn2 in ("load", "loadabs"):
                vid = op2.split()[0]
                sym = sym_for_id(ctx, vid)
                kind2 = ("int" if sym.endswith("___Counter")
                         else ctx.symbol_kinds.get(sym, "obj"))
                case_stack.append(StackValue(sym, kind2, iv.line_no))
            elif mn2 in ("loadrel", "pushrel"):
                vid = op2.split()[0]
                if vid == "0x00":
                    add_diagnostic(ctx, "error", "control-flow", func_name, iv.raw,
                                   "dispatch case attempted to use return-address local",
                                   iv.line_no)
                    raise ValueError("unsupported return-address local in dispatch case")
                alias = readonly_rel_aliases.get(vid)
                if alias is not None:
                    case_stack.append(replace(alias, source_line=iv.line_no))
                else:
                    used_locals.add(vid)
                    case_stack.append(StackValue(local_names.get(vid, f"loc_{vid}"),
                                                 local_kinds.get(vid, "val"), iv.line_no))
            elif mn2 == "pushtop":
                if not case_stack:
                    raise ValueError("dispatch case pushtop on empty stack")
                case_stack.append(replace(case_stack[-1]))
            elif mn2 == "pop":
                if case_stack:
                    value = case_stack.pop()
                    if value.pending_expr:
                        out.append(body_prefix + f"{value.t};")
            elif mn2 in ("store", "storeabs"):
                if mn2 == "storeabs":
                    vid = op2.split()[0]
                    var_name = sym_for_id(ctx, vid)
                    val2 = pop_val(case_stack)
                else:
                    val2 = pop_val(case_stack)
                    slot = pop_val(case_stack)
                    slot_id = slot.t.strip().strip('"')
                    if slot_id.startswith("loc_"):
                        local_id = slot_id[4:]
                        local_name = local_assignment_name(local_id, val2)
                        out.append(body_prefix + f"{local_name} = {val2.t};")
                        continue
                    var_name = ctx.names.get(slot_id)
                    if var_name is None:
                        raise ValueError(f"unresolved dispatch store slot {slot_id}")
                if var_name.endswith("___Counter"):
                    ctx.counters.add(var_name)
                elif var_name not in ASCOMMON_GLOBALS:
                    declare_global(ctx, var_name, val2.t)
                out.append(body_prefix + f"{var_name} = {val2.t};")
                if (mn2 == "store" and val2.k == "obj"
                        and len(readonly_rel_slots) == 1):
                    scratch_id = next(iter(readonly_rel_slots))
                    readonly_rel_aliases[scratch_id] = StackValue(
                        var_name, "obj", iv.line_no,
                        confidence="shipping141-compiler-idiom", pending_expr=False)
                    add_diagnostic(
                        ctx, "info", "vm-compiler-idiom", func_name, iv.raw,
                        f"aliased read-only relative slot {scratch_id} to stored Object {var_name}",
                        iv.line_no, var_name)
            elif mn2 == "cvtstore":
                val2 = pop_val(case_stack)
                slot = pop_val(case_stack)
                slot_id = slot.t.strip().strip('"')
                if slot_id.startswith("loc_"):
                    local_id = slot_id[4:]
                    local_name = local_assignment_name(local_id, val2)
                    out.append(body_prefix + f"{local_name} = {val2.t};")
                else:
                    var_name = ctx.names.get(slot_id)
                    if var_name is None:
                        raise ValueError(f"unresolved dispatch cvtstore slot {slot_id}")
                    if var_name.endswith("___Counter"):
                        ctx.counters.add(var_name)
                    else:
                        declare_global(ctx, var_name, val2.t)
                    out.append(body_prefix + f"{var_name} = {val2.t};")
                stored_value_name = local_name if slot_id.startswith("loc_") else var_name
                case_stack.append(cvtstore_result_value(stored_value_name, val2, iv.line_no))
            elif mn2 == "storerel":
                vid = op2.split()[0] if op2 else "0x00"
                if vid == "0x00":
                    raise ValueError("unsupported return-address storerel in dispatch case")
                val2 = pop_val(case_stack)
                if vid.startswith("0x"):
                    local_name = local_assignment_name(vid, val2)
                    out.append(body_prefix + f"{local_name} = {val2.t};")
                else:
                    var_name = resolve_global(ctx, vid)
                    declare_global(ctx, var_name, val2.t)
                    out.append(body_prefix + f"{var_name} = {val2.t};")
            elif mn2.startswith("cuscall"):
                skipped2 = handle_cuscall(ctx, iv, case_stack, out, cind,
                                          func_name, events_by_owner,
                                          event_name_for_target,
                                          registration_state, items, item_index)
                if skipped2:
                    raise ValueError("compound cuscall is unsupported in dispatch case")
            else:
                raise ValueError(f"unsupported dispatch case instruction {mn2}")
        if case_stack:
            # A well-formed compiler case consumes its temporary values before
            # the merge. Keep this strict so a hidden value-flow dependency
            # cannot be silently discarded.
            raise ValueError(
                f"dispatch case {case_label} leaves {len(case_stack)} stack values")

    loop_headers = {}
    backward_jmps = []
    for index, (kind, value) in enumerate(items):
        if kind != "inst" or value.mnemonic != "jmp":
            continue
        target = value.operand.split()[0]
        target_index = label_positions.get(target)
        if target_index is not None and target_index < index:
            backward_jmps.append((target_index, index))
    for index, (kind, value) in enumerate(items):
        if kind != "inst" or value.mnemonic != "jmp":
            continue
        target = value.operand.split()[0]
        target_index = label_positions.get(target)
        if target_index is None or target_index > index:
            continue
        # A common BVM polling loop has a backward jump and a forward
        # conditional branch inside the loop that names its exit label.
        # Scan the whole loop body (target..jmp); an exit candidate must not
        # branch to a label INSIDE the body (those are inner dispatch chains),
        # and it must not be the loop header itself.
        exit_label = None
        # Dispatch ladders (case-end jumps back to setup blocks) nest
        # backward jumps inside the candidate's body region - the ladder's
        # case-end jmp sits AFTER the case's conditional. Check the whole
        # body for any backward jump first: a real polling loop has none.
        has_nested_backward = False
        for inner_index in range(target_index + 1, index):
            inner_kind, inner_value = items[inner_index]
            if inner_kind != "inst":
                continue
            if inner_value.mnemonic == "jmp":
                inner_target = inner_value.operand.split()[0]
                inner_target_index = label_positions.get(inner_target)
                if inner_target_index is not None and inner_target_index < inner_index:
                    has_nested_backward = True
                    break
        if not has_nested_backward:
            for inner_index in range(target_index + 1, index):
                inner_kind, inner_value = items[inner_index]
                if inner_kind != "inst":
                    continue
                if inner_value.mnemonic not in ("jmpf", "jmpt", "jmpne", "jmpe"):
                    continue
                candidate = inner_value.operand.split()[0]
                candidate_index = label_positions.get(candidate)
                if candidate_index is not None and target_index < candidate_index < index:
                    continue  # branch to a label inside the loop body - not an exit
                if (candidate_index is not None or candidate in ctx.epilogue_labels) and candidate != target:
                    # The candidate must not be the dispatch-ladder case
                    # label: those lie inside another backward jump's body
                    # (the next case's range). A real loop exit is not
                    # nested inside any other backward jump.
                    nested_in_other = False
                    if candidate_index is not None:
                        for (ot, oj) in backward_jmps:
                            if (ot, oj) != (target_index, index) and ot < candidate_index < oj:
                                nested_in_other = True
                                break
                    if not nested_in_other:
                        exit_label = candidate
                        break
        if exit_label is not None:
            loop_headers[target] = exit_label
    # Counter guard at entry
    counter, counter_enabled, counter_threshold, consumed = match_counter_guard(items, 0)
    start_at = 0
    if counter:
        start_at = consumed
        ctx.counter_guards[func_name] = {
            "counter": counter,
            "enabled": counter_enabled,
            "threshold": counter_threshold,
        }
        ctx.counters.add(sym_for_id(ctx, counter))
        # After the guard the flow continues at the jmpf target (next label).
        dead = False

    def match_forward_body_after_terminal_fallthrough(index, target):
        """Recognize the EDF5 compiler idiom::

            conditional-branch body_label
            jmp function_epilogue
        body_label:
            ...

        The physical fall-through path is only an early function exit.  It
        must not become an empty ``if`` when void-event returns are suppressed
        for the EDF6 thread/sync wrapper.  Return the body-label item index
        only for this exact three-item layout; broader CFG shapes remain on the
        normal structurer path.
        """
        target_index = label_positions.get(target)
        if target_index is None or target_index != index + 2:
            return None
        next_kind, next_value = items[index + 1]
        body_kind, body_value = items[target_index]
        if next_kind != "inst" or next_value.mnemonic != "jmp":
            return None
        if body_kind != "label" or body_value != target:
            return None
        exit_target = next_value.operand.split()[0] if next_value.operand else ""
        if exit_target not in ctx.epilogue_labels:
            return None
        return target_index

    i = start_at
    while i < n:
        kind, val = items[i]
        if kind == "label":
            flush_pending()
            dead = False
            suppress_return = False
            close_blocks_to(val)
            if val in counted_loops:
                loop = counted_loops[val]
                local_name = local_names.get(loop["local_id"], f"loc_{loop['local_id']}")
                out.append(ind() + f"while( {local_name} != {loop['limit']} ){{")
                blocks.append({
                    "kind": "counted_loop",
                    "end": loop["exit_label"],
                    "increment": loop["increment_label"],
                    "local": local_name,
                })
                # Skip the source increment block that is physically between
                # header and body. It is emitted at the body's backedge below.
                i = loop["body_index"] + 1
                continue
            if val in loop_headers:
                out.append(ind() + "while(true){")
                blocks.append({"kind": "loop", "end": loop_headers[val]})
            i += 1
            continue
        inst = val
        if dead:
            i += 1
            continue
        mn = inst.mnemonic
        op = inst.operand
        skipped = 0

        # Flush a create-call left unconsumed (statement context - no
        # following store/pop) before processing anything else.  Push-family
        # instructions are exempt: a create result below pushed call arguments
        # is being consumed as an argument by a following call (e.g. the EDF5
        # `CreateTransporter2(...)` result used as the object of op 3300
        # `GetPartsObject`, which pops the pending value from the stack).
        if (mn not in ("store", "storeabs", "storerel", "cvtstore",
                       "pop", "ret", "exit", "push", "pushstr", "pushrel",
                       "load", "loadabs", "loadrel", "pushtop",
                       # Comparison opcodes consume live expression results from
                       # the VM stack.  In EDF5 the producer may be the immediately
                       # preceding custom query (M000 pushes the numeric threshold
                       # first, then GetTeamObjectCount, then testg).  Flushing a
                       # pending query here emits it as a stray statement and makes
                       # the comparison fall back to literal 0.
                       "testne", "testeq", "teste", "testle", "testge",
                       "testlt", "testgt", "testg", "testl",
                       "testnand", "testor", "testz")):
            flush_pending()

        # ---------------- stack ops ----------------
        if mn == "push":
            tok = op.split()[0] if op else "0"
            stack.append(StackValue(tok, literal_kind(tok), inst.line_no))
        elif mn == "pushstr":
            stack.append(StackValue(normalize_path(op.strip()), "str", inst.line_no))
        elif mn in ("load", "loadabs"):
            vid = op.split()[0]
            sym = sym_for_id(ctx, vid)
            kind2 = ("int" if sym.endswith("___Counter")
                     else ctx.symbol_kinds.get(sym, "obj"))
            stack.append(StackValue(sym, kind2, inst.line_no))
        elif mn in ("loadrel", "pushrel"):
            vid = op.split()[0]
            if vid == "0x00":
                i += 1
                continue  # return address slot
            alias = readonly_rel_aliases.get(vid)
            if alias is not None:
                stack.append(replace(alias, source_line=inst.line_no))
            else:
                used_locals.add(vid)
                stack.append(StackValue(local_names.get(vid, f"loc_{vid}"),
                                        local_kinds.get(vid, "val"),
                                        inst.line_no))
        elif mn == "pushtop":
            if stack:
                stack.append(replace(stack[-1]))
        elif mn == "pop":
            if stack:
                value = stack.pop()
                if value.pending_expr:
                    if value.k == "obj" and len(readonly_rel_slots) == 1:
                        # Canonical shipping141 has exactly one popped-Object compiler idiom of
                        # this form (M012 Func_3): an Object constructor result
                        # is popped, while a never-written relative slot is then
                        # used as that handle.  Materialize the result once into
                        # that target-side scratch Object instead of discarding it.
                        scratch_id = next(iter(readonly_rel_slots))
                        scratch_name = local_assignment_name(scratch_id, value)
                        out.append(ind() + f"{scratch_name} = {value.t};")
                        readonly_rel_aliases[scratch_id] = StackValue(
                            scratch_name, "obj", inst.line_no,
                            confidence="shipping141-compiler-idiom",
                            pending_expr=False)
                        add_diagnostic(
                            ctx, "info", "vm-compiler-idiom", func_name, inst.raw,
                            f"materialized popped Object result into read-only relative slot {scratch_id}",
                            inst.line_no, f"{scratch_name} = {value.t};")
                    else:
                        out.append(ind() + f"{value.t};")
        elif mn == "neg":
            top = pop_val(stack)
            if re.fullmatch(r"\d+", top.t.strip()):
                stack.append(StackValue("-" + top.t.strip(), top.k, inst.line_no))
            else:
                stack.append(StackValue(f"(-{top.t})", top.k, inst.line_no))
        elif mn == "inc":
            top = pop_val(stack)
            stack.append(StackValue(f"({top.t} + 1)", top.k, inst.line_no))
        elif mn == "dec":
            top = pop_val(stack)
            stack.append(StackValue(f"({top.t} - 1)", top.k, inst.line_no))
        elif mn == "or":
            v1 = pop_val(stack)
            v2 = pop_val(stack)
            stack.append(StackValue(
                f"({to_bool(v2)} || {to_bool(v1)})", "bool", inst.line_no))
        elif mn == "and":
            # BVM AND is integer bitwise AND. EDF4.1 DLC2 M990 uses
            # `air_raid_count & 1` as an even/odd test.
            v1 = pop_val(stack); v2 = pop_val(stack)
            stack.append(StackValue(f"({v2.t} & {v1.t})", "int", inst.line_no))
        elif mn in ("add", "sub", "mult", "div", "mod"):
            v1 = pop_val(stack)
            v2 = pop_val(stack)
            opch = {"add": "+", "sub": "-", "mult": "*", "div": "/", "mod": "%"}[mn]
            result_kind = "float" if "float" in (v1.k, v2.k) else merge_kind(v1.k, v2.k)
            stack.append(StackValue(f"({v2.t} {opch} {v1.t})", result_kind,
                                    inst.line_no))

        # ---------------- stores (Phase 5) ----------------
        elif mn in ("store", "storeabs"):
            if mn == "storeabs":
                vid = op.split()[0]
                var_name = sym_for_id(ctx, vid)
                val2 = pop_val(stack)
            else:
                val2 = pop_val(stack)
                slot = pop_val(stack)
                slot_id = slot.t.strip().strip('"')
                if slot_id.startswith("loc_"):
                    local_id = slot_id[4:]
                    local_name = local_assignment_name(local_id, val2)
                    out.append(ind() + f"{local_name} = {val2.t};")
                    i += 1
                    continue
                var_name = ctx.names.get(slot_id)
                if var_name is None:
                    emitted = (f"// UNRESOLVED store into slot {slot_id} = "
                               f"{val2.t};")
                    if val2.pending_expr:
                        out.append(ind() + f"{val2.t};")
                    out.append(ind() + emitted)
                    add_diagnostic(
                        ctx, "error", "store", func_name, inst.raw,
                        f"absolute store destination {slot_id} is not in the name table",
                        inst.line_no, emitted)
                    i += 1
                    continue
            if var_name.endswith("___Counter") and (
                    val2.pending_expr or val2.k in ("obj", "object_group")):
                if val2.pending_expr:
                    out.append(ind() + f"{val2.t};")
                emitted = (f"// INVALID STORE: {var_name} receives "
                           f"{val2.t};")
                out.append(ind() + emitted)
                add_diagnostic(
                    ctx, "error", "store", func_name, inst.raw,
                    f"Create/object value would be assigned to counter {var_name}",
                    inst.line_no, emitted)
            elif var_name.endswith("___Counter"):
                ctx.counters.add(var_name)
                out.append(ind() + f"{var_name} = {val2.t};")
            elif var_name in ASCOMMON_GLOBALS:
                out.append(ind() + f"{var_name} = {val2.t};")
            else:
                declare_global(ctx, var_name, val2.t)
                out.append(ind() + f"{var_name} = {val2.t};")
            if (mn == "store" and var_name is not None and val2.k == "obj"
                    and len(readonly_rel_slots) == 1):
                # Canonical shipping141 M047 Func_3: dynamic store writes the
                # freshly created Object to a named RAS slot, while the compiler
                # later reads the same handle through a read-only relative slot.
                # store itself retains nothing on the operand stack.
                scratch_id = next(iter(readonly_rel_slots))
                readonly_rel_aliases[scratch_id] = StackValue(
                    var_name, "obj", inst.line_no,
                    confidence="shipping141-compiler-idiom", pending_expr=False)
                add_diagnostic(
                    ctx, "info", "vm-compiler-idiom", func_name, inst.raw,
                    f"aliased read-only relative slot {scratch_id} to stored Object {var_name}",
                    inst.line_no, var_name)
        elif mn == "cvtstore":
            # cvtstore uses an absolute slot value on the stack and leaves the
            # converted value on the stack.  It is not a relative-local store;
            # confusing the two loses float globals such as friend_level.
            val2 = pop_val(stack)
            slot = pop_val(stack)
            slot_id = slot.t.strip().strip('"')
            if slot_id.startswith("loc_"):
                local_id = slot_id[4:]
                local_name = local_assignment_name(local_id, val2)
                out.append(ind() + f"{local_name} = {val2.t};")
            else:
                var_name = ctx.names.get(slot_id)
                if var_name is None:
                    emitted = f"// UNRESOLVED cvtstore into slot {slot_id} = {val2.t};"
                    out.append(ind() + emitted)
                    add_diagnostic(
                        ctx, "error", "store", func_name, inst.raw,
                        f"cvtstore destination {slot_id} is not in the name table",
                        inst.line_no, emitted)
                elif var_name.endswith("___Counter"):
                    ctx.counters.add(var_name)
                    out.append(ind() + f"{var_name} = {val2.t};")
                else:
                    declare_global(ctx, var_name, val2.t)
                    out.append(ind() + f"{var_name} = {val2.t};")
            # The VM leaves the *stored value* on the stack.  If val2 is a
            # side-effecting/pending expression (notably CreateEnemy2), pushing
            # its source expression here would execute it a second time when the
            # following store consumes it.  Reuse the lvalue that now holds the
            # result instead: source `create; cvtstore A; store B` means one
            # constructor call whose result is assigned to both A and B.
            stored_value_name = local_name if slot_id.startswith("loc_") else var_name
            stack.append(cvtstore_result_value(stored_value_name, val2, inst.line_no))
        elif mn == "storerel":
            vid = op.split()[0] if op else "0x00"
            if vid == "0x00" and mn == "storerel":
                i += 1
                continue  # return address save
            if vid.startswith("0x"):
                val2 = pop_val(stack)
                local_name = local_assignment_name(vid, val2)
                out.append(ind() + f"{local_name} = {val2.t};")
            else:
                var_name = resolve_global(ctx, vid)
                val2 = pop_val(stack)
                declare_global(ctx, var_name, val2.t)
                out.append(ind() + f"{var_name} = {val2.t};")
        elif mn in ("addrel", "subrel"):
            pass  # local frame handling - covered by function boundaries
        elif mn in ("ftoi", "itof"):
            a = pop_val(stack)
            target_type = "int" if mn == "ftoi" else "float"
            stack.append(StackValue(f"{target_type}({a.t})", target_type,
                                    inst.line_no))
        elif mn == "ret" or mn == "exit":
            flush_pending()
            emit_return()
            dead = True

        # ---------------- comparisons ----------------
        elif mn in ("testne", "testeq", "teste", "testle", "testge", "testlt", "testgt", "testg", "testl"):
            b = pop_val(stack)
            a = pop_val(stack)
            opmap = {"testne": "!=", "testeq": "==", "testle": ">=",
                     "teste": "==", "testge": "<=", "testlt": "<", "testgt": ">",
                     "testg": "<", "testl": ">"}
            # Note: decompiler comments define the VM semantics: testg = "A < B",
            # testle = "A >= B", testge = "A <= B", testl = "A > B".
            # (verified against known-working hand-ported EDF6 natives:
            #  testg(GetDifficulty(), 4) -> "GetDifficulty() < INFERNO").
            stack.append(StackValue(build_cmp(a, b, opmap[mn]), "bool",
                                    inst.line_no))
        elif mn == "testnand":
            b = pop_val(stack)
            a = pop_val(stack)
            stack.append(StackValue(f"({to_bool(a)} && {to_bool(b)})", "bool",
                                    inst.line_no))
        elif mn == "testor":
            b = pop_val(stack)
            a = pop_val(stack)
            stack.append(StackValue(f"({to_bool(a)} || {to_bool(b)})", "bool",
                                    inst.line_no))
        elif mn == "testz":
            a = pop_val(stack)
            stack.append(StackValue(f"!({to_bool(a)})", "bool", inst.line_no))

        # ---------------- branches (Phase 3) ----------------
        elif mn in ("jmpf", "jmpt"):
            target = op.split()[0]
            cond = pop_val(stack, "true")
            if mn == "jmpt":
                cond = StackValue(f"!({to_bool(cond)})", "bool", inst.line_no)
            else:
                cond = StackValue(to_bool(cond), "bool", inst.line_no)
            ct = cond.t.strip()
            # A conditional transfer from inside a recognized backward polling
            # loop to that loop's exit label is the loop guard.  The normal
            # structurer represents fall-through as an if-body, but inside
            # ``while(true)`` that loses the exit edge and makes the loop
            # infinite.  Preserve the branch-to-exit explicitly as break.
            if (blocks and blocks[-1]["kind"] == "loop"
                    and blocks[-1].get("end") == target):
                out.append(ind() + f"if( {ct} == false ) break;")
                add_diagnostic(ctx, "info", "control-flow", func_name, inst.raw,
                               "structured polling-loop conditional exit as break",
                               inst.line_no)
                i += 1
                continue
            terminal_body_index = match_forward_body_after_terminal_fallthrough(i, target)
            if terminal_body_index is not None:
                # ``ct`` is the physical fall-through condition in the existing
                # normalizer.  In this compiler idiom the fall-through path is
                # nothing but ``jmp function_epilogue``.  A constant-false VM
                # scaffold predicate therefore means the useful body is unconditional.
                if ct in ("false", "0"):
                    add_diagnostic(ctx, "info", "control-flow", func_name, inst.raw,
                                   "elided constant-false terminal fallthrough; useful body retained",
                                   inst.line_no)
                    i = terminal_body_index
                    continue
                # Otherwise preserve the source early exit explicitly, then skip
                # the redundant terminal jump and continue at the useful body label.
                # Returning from generated usercode is safe: the outer event wrapper
                # performs the EDF6 thread-sync update/wait after usercode returns.
                out.append(ind() + f"if( {ct} ) return;")
                registration_state["continuation_guards"].append(f"!({ct})")
                add_diagnostic(ctx, "info", "control-flow", func_name, inst.raw,
                               "structured conditional-body / terminal-fallthrough early return",
                               inst.line_no)
                i = terminal_body_index
                continue
            if ct in ("true", "1"):
                suppress_return = True   # fall-through is the taken path
                i += 1
                continue
            if ct in ("false", "0"):
                dead = True
                i += 1
                continue
            if target in ctx.epilogue_labels:
                if return_kind is not None:
                    add_diagnostic(ctx, "error", "call", func_name, inst.raw,
                                   "conditional value-return epilogue needs explicit return-value structuring",
                                   inst.line_no)
                    out.append(ind() + f"// UNRESOLVED VALUE RETURN: if( {ct} == false )")
                elif registration_state.get("current") is not None:
                    # Source RegisterEvent already executed before this branch.
                    # Target registration is emitted later, after usercode, so a
                    # literal return here would incorrectly skip the registration.
                    # Preserve the branch only as a predicate on later factors.
                    registration_state["continuation_guards"].append(ct)
                    add_diagnostic(ctx, "info", "event", func_name, inst.raw,
                                   "suppressed post-RegisterEvent epilogue return; preserved as factor guard",
                                   inst.line_no)
                else:
                    out.append(ind() + f"if( {ct} == false ) return;")
                    registration_state["continuation_guards"].append(ct)
            else:
                out.append(ind() + f"if( {ct} ){{")
                blocks.append({"kind": "if", "end": target, "guard": ct})
        elif mn in ("jmpne", "jmpe"):
            target = op.split()[0]
            b = pop_val(stack)
            a = pop_val(stack)
            comparison = "!=" if mn == "jmpne" else "=="
            cond = f"({a.t} {comparison} {b.t})"
            if (blocks and blocks[-1]["kind"] == "loop"
                    and blocks[-1].get("end") == target):
                out.append(ind() + f"if( {cond} ) break;")
                add_diagnostic(ctx, "info", "control-flow", func_name, inst.raw,
                               "structured polling-loop comparison exit as break",
                               inst.line_no)
                i += 1
                continue
            terminal_body_index = match_forward_body_after_terminal_fallthrough(i, target)
            if terminal_body_index is not None:
                # cuscall1 1 is EDF5 VM scheduler/progress scaffold, not a
                # gameplay predicate. Exact44 emits the useful body directly
                # for the canonical ``scaffold_result != 0`` gate. Once the
                # custom call has been lowered to its truthy sentinel, do not
                # re-materialize the VM-only epilogue edge as AngelScript.
                if (comparison == "!=" and a.confidence == "vm-scaffold"
                        and a.t.strip() == "1" and b.t.strip() in ("0", "0.0", "0.0f")):
                    add_diagnostic(ctx, "info", "vm-scaffold", func_name, inst.raw,
                                   "elided VM scaffold continuation gate before terminal fallthrough",
                                   inst.line_no)
                    i = terminal_body_index
                    continue
                # ``cond`` is true when the branch enters the useful body.  The
                # opposite (physical fall-through) path immediately exits the
                # source function, so emit that early return explicitly.
                inverse = "==" if comparison == "!=" else "!="
                return_guard = f"({a.t} {inverse} {b.t})"
                out.append(ind() + f"if( {return_guard} ) return;")
                registration_state["continuation_guards"].append(f"!({return_guard})")
                add_diagnostic(ctx, "info", "control-flow", func_name, inst.raw,
                               "structured comparison-body / terminal-fallthrough early return",
                               inst.line_no)
                i = terminal_body_index
                continue
            if target in ctx.epilogue_labels:
                # jmpne/jmpe jump when `comparison` holds; jumping to the
                # function end means returning under that condition.
                if return_kind is not None:
                    add_diagnostic(ctx, "error", "call", func_name, inst.raw,
                                   "conditional value-return epilogue needs explicit return-value structuring",
                                   inst.line_no)
                    out.append(ind() + f"// UNRESOLVED VALUE RETURN: if( {cond} )")
                elif registration_state.get("current") is not None:
                    registration_state["continuation_guards"].append(f"!({cond})")
                    add_diagnostic(ctx, "info", "event", func_name, inst.raw,
                                   "suppressed post-RegisterEvent epilogue return; preserved as factor guard",
                                   inst.line_no)
                else:
                    out.append(ind() + f"if( {cond} ) return;")
                    registration_state["continuation_guards"].append(f"!({cond})")
            else:
                # jmpne/jmpe jump when `comparison` holds; the if-body holds
                # the fall-through code, so the if-condition is the inverse
                # comparison (verified against source semantics: M010 ASM
                # `push 0; jmpne location_1278` never jumps, so the
                # location_1278 block must be skipped - the old `if( (0 != 0) ){`
                # emitted it unconditionally).
                inverse = "==" if comparison == "!=" else "!="
                branch_guard = f"({a.t} {inverse} {b.t})"
                out.append(ind() + f"if( {branch_guard} ){{")
                blocks.append({"kind": "if", "end": target, "guard": branch_guard})
        elif mn == "jmp":
            target = op.split()[0]
            if i in dispatch_switches:
                sw = dispatch_switches[i]
                selector = pop_val(stack)
                out.append(ind() + f"switch( {selector.t} ){{")
                # Preserve source comparison order while grouping constants
                # that share one case body (e.g. difficulty 3 and 4).
                label_to_consts = {}
                label_order = []
                for const, case_label in sw["cases"]:
                    if case_label not in label_to_consts:
                        label_to_consts[case_label] = []
                        label_order.append(case_label)
                    label_to_consts[case_label].append(const)
                for case_label in label_order:
                    for const in label_to_consts[case_label]:
                        out.append(ind() + f"    case {const}:")
                    emit_dispatch_case(case_label, ind() + "        ")
                    out.append(ind() + "        break;")
                out.append(ind() + "    default:")
                if not sw.get("default_is_empty_fallthrough"):
                    emit_dispatch_case(sw["default"], ind() + "        ")
                out.append(ind() + "        break;")
                out.append(ind() + "}")
                add_diagnostic(
                    ctx, "info", "control-flow", func_name, inst.raw,
                    (f"structured backward-layout dispatch {sw['dispatch_label']} "
                     f"as switch with {len(sw['cases'])} explicit cases"),
                    inst.line_no)
                # Skip the physical case bodies and comparison ladder. Resume
                # exactly at their common merge label.
                i = label_positions[sw["merge"]]
                continue
            if (blocks and blocks[-1]["kind"] == "counted_loop"
                    and target == blocks[-1].get("increment")):
                loop_local = blocks[-1]["local"]
                out.append(ind() + f"{loop_local} = ({loop_local} + 1);")
                out.append(ind() + "continue;")
                dead = True
            elif target in ctx.epilogue_labels:
                if suppress_return:
                    suppress_return = False
                else:
                    emit_return()
                dead = True
            elif target in loop_headers and label_positions[target] <= i:
                out.append(ind() + "continue;")
                dead = True
            elif blocks and blocks[-1]["kind"] == "if":
                if label_positions.get(target, -1) < i:
                    # Backward target: dispatch-chain case end. The branch
                    # body is done and the case's setup code was already
                    # emitted at its own label, so close the if flat (the
                    # next case starts at the jmpne's target label).
                    blocks.pop()
                    out.append(ind() + "}")
                    dead = True
                else:
                    # true branch ends -> the jump target is the merge point
                    # and the code at the if's own end label is the else
                    # branch.
                    parent_if = blocks.pop()
                    out.append(ind() + "} else {")
                    parent_guard = parent_if.get("guard", "")
                    else_guard = f"!({parent_guard})" if parent_guard else ""
                    blocks.append({"kind": "else", "end": target, "guard": else_guard})
                    dead = True
            elif blocks and blocks[-1]["kind"] == "else":
                # Dispatch-chain final branch: an open else block (from a
                # `} else {` conversion) whose body ends with a jump back
                # into code already emitted at its own label. Close every
                # open else block; the dispatch target needs no re-emission.
                while blocks and blocks[-1]["kind"] == "else":
                    blocks.pop()
                    out.append(ind() + "}")
                dead = True
            elif target in label_positions:
                if label_positions[target] < i:
                    if blocks:
                        add_diagnostic(
                            ctx, "error", "control-flow", func_name, inst.raw,
                            f"backward dispatch transfer to {target} requires block restructuring",
                            inst.line_no)
                    else:
                        # Final dispatch-chain case: the branch ends with a
                        # jump back into code already emitted at its own
                        # label (setup blocks before the ladder). No block is
                        # open; nothing to emit - note and continue.
                        add_diagnostic(
                            ctx, "warning", "control-flow", func_name, inst.raw,
                            f"backward dispatch transfer to {target} resolved to already-emitted code",
                            inst.line_no)
                dead = True
            else:
                out.append(ind() + f"// UNHANDLED CONTROL FLOW: goto {target}")
                add_diagnostic(
                    ctx, "error", "control-flow", func_name, inst.raw,
                    f"unhandled jump target {target}", inst.line_no,
                    f"// UNHANDLED CONTROL FLOW: goto {target}")
                dead = True

        # ---------------- calls ----------------
        elif mn == "call":
            target = op.split()[0] if op else ""
            wrapper = ctx.loc_to_wrapper.get(target)
            if wrapper == "CruiseAndRespawn":
                speed = pop_val(stack, source_line=inst.line_no).t
                route = pop_val(stack, source_line=inst.line_no).t
                position = pop_val(stack, source_line=inst.line_no).t
                carrier = pop_val(stack, source_line=inst.line_no).t
                expr = (f"CruiseAndRespawn({carrier}, {position}, {route}, "
                        f"{speed})")
                stack.append(StackValue(expr, "obj", inst.line_no,
                                        pending_expr=True))
            elif wrapper and wrapper in KNOWN_HELPERS:
                mapping = KNOWN_HELPERS[wrapper]
                if mapping is None:
                    args = []
                    out.append(ind() + f"// COVERED: {wrapper}(...) is provided by the EDF6 shell")
                elif mapping[1] == "special_clear_common":
                    wait = pop_val(stack).t
                    out.append(ind() + f'MissionClear_Common({wait}, "app:/ui/lyt_HUiMissionCleared.sgo");')
                elif mapping[1] == "special_fog4":
                    # EDF5 helper carries six values; EDF6's active exposed API uses
                    # the semantic 4-tuple (source args 0,2,3,5). Runtime-qualified
                    # in M200/M201.
                    args = [pop_val(stack).t for _ in range(6)]
                    args.reverse()
                    out.append(ind() + f"SceneEffect_Fog({args[0]}, {args[2]}, {args[3]}, {args[5]});")
                else:
                    emit_name, argc = mapping
                    args = [pop_val(stack).t for _ in range(argc)]
                    args.reverse()
                    out.append(ind() + f"{emit_name}({', '.join(args)});")
            elif wrapper:
                sig = ctx.wrapper_sigs.get(wrapper)
                if sig is not None:
                    argc = len(sig["param_source_types"])
                    values = [pop_val(stack, source_line=inst.line_no) for _ in range(argc)]
                    values.reverse()
                    ctx.function_call_args.setdefault(wrapper, []).append(values)
                    call = f"{wrapper}({', '.join(value.t for value in values)})"
                    rkind = ctx.wrapper_return_kinds.get(wrapper)
                    if sig.get("return_source_type") != "void":
                        stack.append(StackValue(call, rkind or source_type_kind(sig["return_source_type"]),
                                                inst.line_no, pending_expr=True))
                    else:
                        out.append(ind() + call + ";")
                else:
                    out.append(ind() + f"{wrapper}();")
                if wrapper not in ctx.emitted_plain_funcs:
                    ctx.emitted_plain_funcs.add(wrapper)
                    ctx.pending_plain_funcs.append(wrapper)
            else:
                out.append(ind() + f"// UNHANDLED call {target}")
                add_diagnostic(
                    ctx, "error", "call", func_name, inst.raw,
                    f"unknown subroutine target {target}", inst.line_no,
                    f"// UNHANDLED call {target}")
        elif mn.startswith("cuscall"):
            registration_state["active_block_guards"] = [
                block.get("guard", "") for block in blocks if block.get("guard")
            ]
            # Attach source-opcode provenance to target statements emitted
            # directly by a cuscall. This lets semantic gates distinguish the
            # same EDF6 helper reached through different EDF5 transactions
            # (e.g. direct 3152 SetAiFollow vs compound 1013 lowering).
            _prov_start = len(out)
            skipped = handle_cuscall(ctx, inst, stack, out, ind, func_name,
                                     events_by_owner, event_name_for_target,
                                     registration_state, items, i)
            _bank = mn[len("cuscall"):]
            _op = inst.operand.split()[0] if inst.operand else "?"
            _marker = f" /* EDF5_CUSCALL:{_bank}:{_op} */"
            for _oi in range(_prov_start, len(out)):
                _line = out[_oi]
                if (_line.strip() and not _line.lstrip().startswith("//")
                        and "EDF5_CUSCALL:" not in _line):
                    out[_oi] = _line + _marker
        else:
            skipped = 0
            out.append(ind() + f"// UNHANDLED: {inst.raw}")
            add_diagnostic(
                ctx, "error", "instruction", func_name, inst.raw,
                f"unhandled ASM instruction {mn}", inst.line_no,
                f"// UNHANDLED: {inst.raw}")
        i += 1
        i += skipped

    while blocks:
        blocks.pop()
        out.append(ind() + "}")
    flush_pending()
    if registration_state["pending_factors"]:
        add_diagnostic(
            ctx, "error", "event", func_name, "",
            "event factors remained without a later RegisterEvent")
    if used_locals or local_decl_kinds:
        for vid in used_locals:
            name = local_names.setdefault(vid, f"loc_{vid}")
            local_decl_kinds.setdefault(name, local_kinds.get(vid, "val"))

        def local_type(name, kind):
            if kind == "object_group":
                return "ObjectGroup"
            if kind == "ui":
                return "UI"
            if kind == "obj":
                return "Object"
            if kind == "float":
                return "float"
            if kind == "bool":
                return "bool"
            if kind == "str":
                return "string"
            if kind == "unknown":
                values = local_assigns.get(name, [])
                evidence = ", ".join(
                    f"{value.k}@{value.source_line}:{value.t}"
                    for value in values)
                add_diagnostic(
                    ctx, "error", "type", func_name, "",
                    f"local {name} receives incompatible stack kinds ({evidence})",
                    emitted=name)
            return "int"
        decls = []
        for name, kind in sorted(local_decl_kinds.items()):
            expected = ctx.local_use_kinds.get((func_name, name))
            if expected is not None:
                # Consumer ABI is authoritative for generic EDF5 VM slots.
                # This is what distinguishes scalar IDs/scales from Object
                # handles when the source storage itself is untyped.
                kind = expected
                local_decl_kinds[name] = expected
            t = local_type(name, kind)
            if t == "Object":
                decls.append(f"    Object {name};")
            elif t == "ObjectGroup":
                decls.append(f"    ObjectGroup {name};")
            elif t == "UI":
                decls.append(f"    UI {name};")
            elif t == "float":
                decls.append(f"    float {name} = 0.0f;")
            elif t == "bool":
                decls.append(f"    bool {name} = false;")
            elif t == "string":
                decls.append(f"    string {name};")
            else:
                decls.append(f"    int {name} = 0;")
        out = decls + out
    return out


def handle_cuscall(ctx, inst, stack, out, ind, func_name,
                   events_by_owner, event_name_for_target,
                   registration_state, items, idx):
    """Emit code for a cuscall.

    Returns the number of extra items (after the current one) that were
    consumed by this instruction, e.g. for the EDF5 SetAiObjectDirection_Object
    compound (cuscall0 1004 followed by push <dist>; push 0|1; cuscall0 3173).
    """
    m = re.match(r"cuscall([0-3])\s+(\d+)", inst.mnemonic + " " + inst.operand)
    if not m:
        out.append(ind() + f"// UNHANDLED CUSCALL: {inst.raw}")
        return 0
    bank = m.group(1)
    op = m.group(2)

    
    def to_bool_expr(val):
        if val in ("1", "1.0", "1.0f", "1.000000", "true", "True"): return "true"
        if val in ("0", "0.0", "0.0f", "0.000000", "false", "False"): return "false"
        return f"({val} != 0)"
    def pop_sv(default="0"):
        return pop_val(stack, default, inst.line_no)
    def pop_arg(default="0"):
        return pop_sv(default).t
    def pop_expected(kind, default="0"):
        value = pop_sv(default)
        mark_value_kind(ctx, func_name, value, kind)
        return value.t

    def omit(severity, kind, message, emitted=None):
        if emitted and emitted.startswith("// OMITTED"):
            emitted = emitted.replace(
                "// OMITTED",
                f"// OMITTED [severity={severity}; kind={kind}]", 1)
        if emitted:
            out.append(ind() + emitted)
        add_diagnostic(ctx, severity, kind, func_name, inst.raw,
                       message, inst.line_no, emitted or "")

    expr = None

    if bank != "0":
        # ---------------- cuscall1/2/3 ----------------
        if bank == "1" and op == "0":
            out.append(ind() + "sys_Yield();")
        elif bank == "1" and op == "1":
            arg = pop_arg()
            # EDF5 compiler/VM scaffold query. Exact44 shows this value is
            # consumed by the standard ``!= 0`` continuation gate while the
            # high-level EDF6 port continues unconditionally. Preserve the VM
            # stack contract with a truthy sentinel instead of dropping the
            # result; dropping it makes the following comparison underflow to
            # the generic literal 0 and can synthesize ``if(0 == 0) return``.
            stack.append(StackValue("1", "int", inst.line_no,
                                    confidence="vm-scaffold"))
            add_diagnostic(ctx, "info", "vm-scaffold", func_name, inst.raw,
                           f"cuscall1 1 VM state marker lowered to truthy scaffold result ({arg})",
                           inst.line_no)
        elif bank == "1" and op == "2":
            # EDF5 async/resume progress predicate.  Shipping141 uses this 4917/4917
            # times immediately before jmpf; false enters the useful function body,
            # while true falls through to the source epilogue.  The generated EDF6
            # event wrapper already owns the equivalent m_is_pass gating, so eliding
            # this VM-only predicate must select the useful-body path, not the exit.
            stack.append(StackValue("false", "bool", inst.line_no))
            add_diagnostic(ctx, "info", "vm-scaffold", func_name, inst.raw,
                           "cuscall1 2 VM progress predicate elided to useful-body path", inst.line_no)
        elif bank == "1" and op == "102":
            # EDF4.1 map fog begin/end setter. The EDF6 BVM handler writes
            # these two floats directly to the active map environment at
            # +0x150/+0x154. AngelScript has no direct binding for that raw
            # setter; the native EDF6 EventLight API exposes the same fog
            # distance pair and supports an immediate (duration=0) update.
            far = pop_expected("float"); near = pop_expected("float")
            out.append(ind() +
                       f"EventLightTool_EnvFadeAnimation(EVENT_LIGHT_ENV_FADE_FOG_DISTANCE, {near}, {far}, 0, 0, 0);")
        elif bank == "1" and op == "3003":
            # EDF4.1 compatibility: raw 4.1 table1/3000 is converted by
            # bvm41 to reserved EDF6 BVM id 1/3003.  The canonical EDF6
            # AngelScript API exposes the same operation directly.
            radius = pop_expected("float"); obj = pop_expected("obj")
            out.append(ind() + f"{obj}.SetEncountReportRadius({radius});")
        elif bank == "1" and op == "160":
            v = pop_arg()
            out.append(ind() + f"SetMapEnvironment_SoundReverve({v});")
        elif bank == "1" and op == "10000":
            stack.append(StackValue("IsOnlineMode()", "bool", inst.line_no))
        elif bank == "1" and op == "10003":
            out.append(ind() + "Online_DisconnectedWait();")
        elif bank == "1" and op == "1000":
            interval = pop_arg()
            count = pop_arg()
            level = pop_arg()
            sgo = pop_arg()
            radius = pop_arg()
            point = pop_arg()
            out.append(ind() +
                       f"PointAirStrike({point}, {radius}, {sgo}, {level}, {count}, {interval});")
        elif bank == "3" and op == "1000":
            area = pop_arg()
            out.append(ind() + f"SetMoveArea({area});")
        else:
            emitted = f"// UNHANDLED OPCODE: cuscall{bank} {op}"
            add_diagnostic(
                ctx, "error", "opcode", func_name, inst.raw,
                f"unhandled cuscall{bank} {op}", inst.line_no, emitted)
            out.append(ind() + emitted)
        return 0

    # ---------------- cuscall0 ----------------
    # Event registration
    if op == "2":
        # Consume the three registration args (target, delay, multi).
        pop_val(stack, source_line=inst.line_no)
        pop_val(stack, source_line=inst.line_no)
        pop_val(stack, source_line=inst.line_no)
        evts = registration_state["events"]
        index = registration_state["index"]
        if index < len(evts):
            event = evts[index]
            registration_state["index"] = index + 1
            # Capture the source path predicate at the RegisterEvent opcode.
            # This is NOT interchangeable with factor guards: an early return
            # before RegisterEvent means the registration must not exist at all,
            # whereas an early return after RegisterEvent only changes which
            # factors are attached to an already-created event.
            registration_guards = []
            registration_guards.extend(registration_state.get("continuation_guards", []))
            registration_guards.extend(registration_state.get("active_block_guards", []))
            # M000 is a frozen target-compatibility exception: its tutorial
            # player-class routing intentionally differs from raw EDF5 BVM to
            # preserve the established EDF6 first-player/online behavior.
            # Do not let generic source registration-guard recovery rewrite it.
            if ctx.mission_id == "M000":
                event.guard = ""
            else:
                event.guard = " && ".join(f"({g})" for g in registration_guards if g)
            registration_state["current"] = event
            if registration_state["pending_factors"]:
                event.factors[0:0] = registration_state["pending_factors"]
                registration_state["pending_factors"] = []
            out.append(ind() +
                       f"// RegisterEvent(\"{event.target}\") - armed when this event completes")
        else:
            registration_state["current"] = None
            add_diagnostic(
                ctx, "error", "event", func_name, inst.raw,
                "RegisterEvent has no matching source registration", inst.line_no)
        return 0

    # EDF5 compiler idiom: a synchronous wait opcode can occur at the
    # beginning of an event body immediately BEFORE that body registers its
    # first child event. In the paired M041 source/official port this is not a
    # factor for the child registration; it is an in-body Wait(10), followed
    # by RegisterEvent(child) + Factor_TeamObjectCount(...). Treat only that
    # strict adjacency pattern specially so ordinary post-registration 9000
    # remains Factor_Wait.
    if (op == "9000"
            and registration_state.get("current") is None
            and registration_state.get("index", 0) == 0
            and registration_state.get("events")):
        look = []
        j = idx + 1
        while j < len(items) and len(look) < 4:
            kind2, value2 = items[j]
            if kind2 != "inst":
                break
            look.append(value2)
            j += 1
        if (len(look) == 4
                and [v.mnemonic for v in look] == ["pushstr", "push", "push", "cuscall0"]
                and look[3].operand.split()[:1] == ["2"]):
            wait_value = pop_arg()
            out.append(ind() + f"Wait({wait_value});")
            add_diagnostic(
                ctx, "info", "event", func_name, inst.raw,
                "lowered pre-registration 9000 compiler idiom as in-body Wait",
                inst.line_no, f"Wait({wait_value});")
            return 0

    # Event factors
    factor = make_factor(ctx, op, stack, out, ind, func_name)
    if factor is not None:
        # Factors are buffered for event-block assembly instead of appended to
        # `out`, so tag their source opcode here.
        factor = f"{factor} /* EDF5_CUSCALL:0:{op} */"
        active_guards = []
        active_guards.extend(registration_state.get("continuation_guards", []))
        active_guards.extend(registration_state.get("active_block_guards", []))
        guard = " && ".join(f"({g})" for g in active_guards if g)
        factor_item = EventFactor(factor, guard)
        ce = registration_state.get("current")
        if ce is not None:
            ce.factors.append(factor_item)
        else:
            registration_state["pending_factors"].append(factor_item)
            add_diagnostic(
                ctx, "warning", "event", func_name, inst.raw,
                f"factor {factor} precedes its source RegisterEvent and is queued",
                inst.line_no)
        return 0

    # Loading shell cuscalls - covered by the generated Main() shell.
    if op in ("5", "10", "11", "12", "16", "10000"):
        names5 = {"5": "InitializeCommon", "10": "BeginLoading",
                  "11": "EndLoading", "12": "WaitPreload",
                  "16": "PreloadPlayerResource", "10000": "Online_WaitStart"}
        out.append(ind() + f"// cuscall0 {op} ({names5[op]}) - handled by loading shell")
        return 0
    if op == "18":
        # EDF5 pre-loading mission-init call (loc_140115491).  The generated
        # EDF6 Main() shell regenerates this whole region (event-thread init
        # through BeginLoading), so there is no per-call EDF6 equivalent and
        # the call is covered by the loading shell.  Pushed arguments are
        # preserved in the comment for source fidelity (the corpus is all-zero
        # except M059's trailing 5).
        args = [pop_arg() for _ in range(4)]
        args.reverse()
        out.append(ind() +
                   f"// cuscall0 18 (mission init, args {', '.join(args)}) - "
                   "covered by loading shell")
        add_diagnostic(
            ctx, "info", "opcode", func_name, inst.raw,
            f"cuscall0 18 mission-init args ({', '.join(args)}) "
            "covered by loading shell",
            inst.line_no,
            f"// cuscall0 18 (mission init, args {', '.join(args)})")
        return 0

    # Preloads
    if op == "13":
        flag = pop_arg()
        res = pop_arg()
        out.append(ind() + f"Preload({res}, -1);")
        return 0
    if op == "14":
        flag = pop_arg()
        weather = pop_arg()
        map_name = pop_arg()
        out.append(ind() + f"PreloadMap({map_name}, {weather}, -1);")
        return 0

    # Map / player
    if op == "100":
        weather = pop_arg()
        map_name = pop_arg()
        out.append(ind() + f"Map({map_name}, {weather});")
        return 0
    if op == "1000":
        spawn = pop_arg()
        expr = f"CreatePlayer({spawn})"
        out.append(ind() + f"{expr};")
        return 0
    if op == "1003":
        expr = "PlayerCount()"
        stack.append(StackValue(expr, "int", inst.line_no))
        return 0
    if op == "1005":
        player = pop_arg()
        stack.append(StackValue(f"GetPlayerSoldierType({player})", "int",
                                inst.line_no))
        return 0
    if op == "1006":
        timeout = pop_arg()
        event = pop_arg()
        player = pop_arg()
        out.append(ind() + f"WaitPlayerEvent({player}, {event}, {timeout});")
        return 0
    if op == "1007":
        mask = pop_arg()
        player = pop_arg()
        out.append(ind() + f"SetPlayerControlMaskFlags({player}, {mask});")
        return 0
    if op in ("1001", "1002"):
        spawn = pop_arg()
        # Exact M000 source/official semantics establish these as opcode-defined
        # player creation modes.  Do not key this on compiler-generated Func_N
        # names: the shooting tutorial intentionally creates a no-weapon player
        # with 1001, then later recreates the player with initial weapons via 1002.
        constructor = {
            "1001": "CreatePlayer_NoWeapon",
            "1002": "CreatePlayer_InitWeapon",
        }[op]
        # Runtime-proven EDF6 compatibility for M000 only: the first legacy
        # NoWeapon creation breaks Wing Diver's active JUMP/FLYING tutorial.
        # Normal CreatePlayer restores movement while later NoWeapon/InitWeapon
        # lifecycle remains source-authentic.  Never redefine opcode 1001
        # globally.
        if (op == "1001" and ctx.mission_id == "M000"
                and spawn == '"プレイヤー"'
                and not ctx.mission_compat_state.get("m000_first_player_done")):
            constructor = "CreatePlayer"
            ctx.mission_compat_state["m000_first_player_done"] = True
        out.append(ind() + f"{constructor}({spawn});")
        return 0
    if op == "20":
        lvl = pop_arg()
        out.append(ind() + f"SetMissionLevel({lvl});")
        return 0
    if op == "1300":
        out.append(ind() + "SetMissionLevelFix();")
        return 0
    if op == "21":
        stack.append(StackValue("GetDifficulty()", "int", inst.line_no))
        return 0
    if op == "8":
        out.append(ind() + "ResetScene();")
        return 0
    if op == "22":
        out.append(ind() + "SetMissionLevelFix();")
        return 0

    # Object creation (returns are resolved by the following store/pop)
    if op == "2000":
        active = pop_arg(); scale = pop_arg(); sgo = pop_arg(); spawn = pop_arg()
        if "e512_dropboat" in sgo.lower():
            expr = f"CreateNeutral({spawn}, {sgo}, {scale})"
        else:
            expr = f"CreateEnemy({spawn}, {sgo}, {scale}, {to_bool_expr(active)})"
    elif op == "2001":
        active = pop_arg(); scale = pop_arg(); sgo = pop_arg(); spawn = pop_arg()
        # EDF5 constructor 2001 maps to EDF6 CreateEnemy2. This is supported
        # by paired EDF5_NEW_SCRIPT evidence and runtime-confirmed on DM019
        # wall-mounted anthill generators. Keep it distinct from 2000.
        expr = f"CreateEnemy2({spawn}, {sgo}, {scale}, {to_bool_expr(active)})"
    elif op == "2002":
        # EDF5: CreateEnemyGroup(waypoint, radius, sgo, count, scale, active)
        # EDF6: same signature (verified vs native M008 "蜘蛛01" groups).
        active = pop_arg(); scale = pop_arg(); count = pop_arg()
        sgo = pop_arg(); radius = pop_arg(); waypoint = pop_arg()
        expr = (f"CreateEnemyGroup({waypoint}, {radius}, {sgo}, {count}, {scale}, "
                f"{to_bool_expr(active)})")
    elif op in ("2004", "2005"):
        # Exact-pair split: 2004 -> surface/spawnpoint helper, 2005 -> UG helper.
        # Both preserve the same seven source arguments.
        time = pop_arg(); active = pop_arg(); scale = pop_arg(); count = pop_arg()
        sgo = pop_arg(); radius = pop_arg(); spawn = pop_arg()
        ctor = "CreateEnemyGroup_Spawn" if op == "2004" else "CreateEnemyGroupUG_Spawn"
        expr = (f"{ctor}({spawn}, {radius}, {sgo}, {count}, {scale}, "
                f"{to_bool_expr(active)}, {time})")
    elif op == "2006":
        active = pop_arg(); scale = pop_arg(); count = pop_arg(); sgo = pop_arg(); shape = pop_arg()
        # Exact 44-pair oracle: 69/69 mission-by-mission. Source 2006 is the
        # flying-area transaction even when the SGO name looks ground-based.
        # Helper family is opcode-defined; never infer it from the asset name.
        expr = f"CreateFlyingEnemyGroup_Area({shape}, {sgo}, {count}, {scale}, {to_bool_expr(active)})"
    elif op == "2008":
        active = pop_arg(); scale = pop_arg(); count = pop_arg(); sgo = pop_arg(); shape = pop_arg()
        # Exact EDF5_NEW_SCRIPT pairs show that 2008 maps to the generic
        # CreateEnemyGroup_Area helper regardless of the SGO being a ground
        # unit or a flyer (M036 is a decisive GiantBee holdout).  The old
        # decompiler label `CreateFlyingEnemyGroup_Area2` is therefore unsafe.
        expr = f"CreateEnemyGroup_Area({shape}, {sgo}, {count}, {scale}, {to_bool_expr(active)})"
    elif op == "2009":
        spawn_delay = pop_arg(); active = pop_arg(); scale = pop_arg(); count = pop_arg()
        sgo = pop_arg(); shape = pop_arg()
        # Exact-pair target API uses the dedicated six-argument transaction.
        # 61/67 source calls are retained explicitly in official ports with the
        # same argument order; the remaining six are in port-simplified branches
        # (M073_5/M079), not mapped to a conflicting target operation.
        expr = (f"CreateEnemyGroup_Area_Spawn({shape}, {sgo}, {count}, {scale}, "
                f"{to_bool_expr(active)}, {spawn_delay})")
    elif op == "2007":
        active = pop_arg(); scale = pop_arg(); count = pop_arg(); sgo = pop_arg()
        route = pop_arg(); shape = pop_arg()
        # Exact EDF5_NEW_SCRIPT pairs (M036/M058/M081: 31/31 calls) and the
        # EDF6 API signature establish the dedicated six-argument route helper.
        # Do not synthesize this as CreateFlyingEnemyGroup_Area(...).SetAiRoute(...):
        # the source opcode is itself a single group+route transaction.
        expr = (f"CreateFlyingEnemyGroup_Area_Route({shape}, {route}, {sgo}, {count}, "
                f"{scale}, {to_bool_expr(active)})")
    elif op == "2010":
        active = pop_arg(); scale = pop_arg(); count = pop_arg(); sgo = pop_arg()
        route = pop_arg(); shape = pop_arg()
        # 2010 has no direct representative in the 44-pair oracle; retain the
        # previous conservative lowering until independently resolved.
        if route in ('"0"', "0", '""'):
            expr = f"CreateFlyingEnemyGroup_Area({shape}, {sgo}, {count}, {scale}, {to_bool_expr(active)})"
        else:
            expr = f"CreateFlyingEnemyGroup_Area({shape}, {sgo}, {count}, {scale}, {to_bool_expr(active)}).SetAiRoute({route})"
    elif op == "2022":
        active = pop_arg(); scale = pop_arg(); count = pop_arg(); sgo = pop_arg()
        distance = pop_arg(); route = pop_arg()
        expr = f"CreateFlyingEnemyGroup_OnRoute({route}, {distance}, {sgo}, {count}, {scale}, {to_bool_expr(active)})"
    elif op == "2030":
        active = pop_arg(); scale_f = pop_arg(); count = pop_arg(); sgo_f = pop_arg()
        scale_l = pop_arg(); sgo_l = pop_arg(); radius = pop_arg(); spawn = pop_arg()
        expr = f"CreateEnemySquad({spawn}, {radius}, {sgo_l}, {scale_l}, {sgo_f}, {count}, {scale_f}, {to_bool_expr(active)})"
    elif op == "2300":
        active = pop_arg(); arming = pop_arg(); group = pop_arg(); obj = pop_arg()
        group_const = {
            "1": "MOVINGFORTRESS_BIG_CANNON",
            "2": "MOVINGFORTRESS_CANNON",
            "4": "MOVINGFORTRESS_SMALL_CANNON1",
            "8": "MOVINGFORTRESS_SMALL_CANNON2",
            "16": "MOVINGFORTRESS_SMALL_CANNON3",
            "32": "MOVINGFORTRESS_SMALL_CANNON_GREEN",
        }.get(group, group)
        arming_const = {
            "0": "MOVINGFORTRESS_FORT",
            "1": "MOVINGFORTRESS_MOVING",
        }.get(arming, arming)
        out.append(ind() +
                   f"{obj}.MovingFortress_Activate({group_const}, {arming_const}, {to_bool_expr(active)});")
        return 0
    elif op == "2200":
        # Exact Sandlot EDF5_NEW_SCRIPT oracle: opcode 2200 lowers to the
        # global SetDropBoatCrew(...) helper, not Object.DropBoat_SetCrew(...).
        # Confirmed across M020_5/M023/M034/M044/M079 (16 source sites).
        active = pop_arg(); fscale = pop_arg(); count = pop_arg(); fsgo = pop_arg()
        lscale = pop_arg(); lsgo = pop_arg(); obj = pop_expected("obj")
        leader_count = "1" if lscale in ("1.0f", "1.0", "1.000000") else lscale
        expr = (f"SetDropBoatCrew({obj}, {lsgo}, {leader_count}, {fsgo}, "
                f"{count}, {fscale}, {to_bool_expr(active)})")
    elif op == "2011":
        # EDF6's five-argument form is CreateEnemy_Spawn, not an area group.
        # The source destination slot remains below these five arguments.
        distance = pop_arg(); active = pop_arg(); hp_scale = pop_arg()
        sgo = pop_arg(); spawn = pop_arg()
        expr = (f"CreateEnemy_Spawn({spawn}, {sgo}, {hp_scale}, "
                f"{to_bool_expr(active)}, {distance})")
    elif op in ("2020", "2021"):
        args = [pop_arg() for _ in range(7 if op == "2020" else min(8, len(stack)))]
        if len(args) >= 7:
            # Source push order: leader, name, radius, sgo, count, (extra), active, scale.
            # EDF6 equivalents (verified against known-working hand-ported natives):
            #   2020 -> CreateEnemy_FollowerGroup(leader, name, radius, sgo, count, scale, active)
            #   2021 -> CreateEnemy_FollowerGroup_Spawn(leader, name, radius, sgo, count, extra, active, scale)
            if op == "2020":
                active = args[0]; scale = args[1]; count = args[2]; sgo = args[3]
                radius = args[4]; name = args[5]; spawn = args[6]
                mark_symbol_kind(ctx, spawn, "obj")
                expr = (f"CreateEnemy_FollowerGroup({spawn}, {name}, {radius}, {sgo}, "
                        f"{count}, {scale}, {to_bool_expr(active)})")
            else:
                scale = args[0]; active = args[1]; extra = args[2]; count = args[3]
                sgo = args[4]; radius = args[5]; name = args[6]; spawn = args[7]
                expr = (f"CreateEnemy_FollowerGroup_Spawn({spawn}, {name}, {radius}, {sgo}, "
                        f"{count}, {extra}, {to_bool_expr(active)}, {scale})")
        else:
            expr = f"// CreateEnemy_FollowerGroup({', '.join(reversed(args))})"
    elif op == "2003":
        # EDF5: CreateEnemyGroup2(waypoint, radius, sgo, count, scale, active)
        # EDF6: CreateEnemyGroupUG with the same signature (verified vs native
        # M001/M027 "敵01_x" groups - UG is used even on surface missions).
        active = pop_arg(); scale = pop_arg(); count = pop_arg()
        sgo = pop_arg(); radius = pop_arg(); waypoint = pop_arg()
        expr = (f"CreateEnemyGroupUG({waypoint}, {radius}, {sgo}, {count}, {scale}, "
                f"{to_bool_expr(active)})")
    elif op == "1013":
        # EDF5 follower-group attach transaction:
        #   leader, spawn/name, radius, semicolon-separated follower SGOs, count, scale
        # Official EDF6 ports fold this into CreateSergentSquad(...) when the
        # leader is g_sergent.  AsCommon.h proves the generic target semantics:
        # CreateFriendGroup(name, radius, sgos, count, scale, true).SetAiFollow(leader).
        # Keep the later source 3400 Follower(n) and 3026 resurrection calls
        # explicit instead of duplicating them in a post-fixup.
        if len(stack) >= 6:
            scale = pop_arg(); count = pop_arg(); sgos = pop_arg(); radius = pop_arg(); name = pop_arg(); leader = pop_arg()
            out.append(ind() +
                       f"CreateFriendGroup({name}, {radius}, {sgos}, {count}, {scale}, true).SetAiFollow({leader});")
            return 0
        else:
            args = [pop_arg() for _ in range(len(stack))]
            omit("error", "spawn",
                 "1013 follower group has insufficient source stack arguments",
                 f"// OMITTED follower-group attach 1013({', '.join(reversed(args))})")
            return 0
    elif op == "1010":
        canRecruit = pop_arg(); scale = pop_expected("float"); sgo = pop_arg(); spawn = pop_arg()
        expr = f"CreateFriend({spawn}, {sgo}, {scale}, {to_bool_expr(canRecruit)})"
    elif op == "1011":
        canRecruit = pop_arg(); hpScale = pop_expected("float"); count = pop_expected("int"); follower = pop_arg()
        leader = pop_arg(); radius = pop_arg(); spawn = pop_arg()
        expr = f"CreateFriendSquad({spawn}, {radius}, {leader}, {follower}, {count}, {hpScale}, {to_bool_expr(canRecruit)})"
    elif op == "1012":
        canRecruit = pop_arg(); scale = pop_expected("float"); count = pop_expected("int"); sgo = pop_arg()
        radius = pop_arg(); spawn = pop_arg()
        expr = f"CreateFriendGroup({spawn}, {radius}, {sgo}, {count}, {scale}, {to_bool_expr(canRecruit)})"
    elif op == "1020":
        scale = pop_arg(); sgo = pop_arg(); spawn = pop_arg()
        expr = f"CreateNeutral({spawn}, {sgo}, {scale})"
    elif op == "1021":
        sgo = pop_arg(); spawn = pop_arg()
        expr = f"CreateVehicle({spawn}, {sgo})"
    elif op == "1029":
        scale = pop_arg(); sgo = pop_arg(); spawn = pop_arg()
        expr = f"CreateVehicle2({spawn}, {sgo}, {scale})"
    elif op == "1022":
        scale = pop_arg()
        s5 = pop_arg(); s4 = pop_arg(); s3 = pop_arg(); s2 = pop_arg(); s1 = pop_arg()
        expr = f"CreateTransporter({s1}, {s2}, {s3}, {s4}, {s5}, {scale})"
    elif op == "1023":
        scale = pop_arg()
        s5 = pop_arg(); s4 = pop_arg(); s3 = pop_arg(); s2 = pop_arg(); s1 = pop_arg()
        expr = f"CreateFriendTransporter({s1}, {s2}, {s3}, {s4}, {s5}, {scale})"
    elif op in ("1025", "1026"):
        sgo = pop_arg()
        spawn = pop_arg()
        constructor = "CreateEventObject2" if op == "1026" else "CreateEventObject"
        expr = f"{constructor}({spawn}, {sgo})"
    elif op == "900":
        scale = pop_arg(); sgo = pop_arg()
        out.append(ind() + f"RegisterMob({sgo}, {scale});")
        return 0
    elif op == "902":
        # EDF5 902 and EDF6 CreateMob_Path are both statement/void operations.
        # Do not leave this as a pending expression: doing so reorders the mob
        # creation after the next side-effecting opcode (paired M008 exposed
        # SendTeamEncount moving before three CreateMob_Path calls).
        end_v = pop_arg(); start_v = pop_arg(); count = pop_arg(); route = pop_arg()
        out.append(ind() + f"CreateMob_Path({route}, {count}, {start_v}, {end_v});")
        return 0
    elif op == "3502":
        group = pop_arg()
        mark_symbol_kind(ctx, group, "int")
        expr = f"GetGroupObjectCount({group})"
    elif op == "3103":
        obj = pop_arg()
        expr = f"IsAiMoveEnd({obj})"

    # Object methods / state
    elif op == "1004":
        team = pop_arg(); obj = pop_arg()
        # EDF5 encodes SetAiObjectDirection_Object(obj, target, dist, b) as a
        # compound of two cuscall instructions: cuscall0 1004 (obj, target)
        # followed immediately by push <dist>; push 0|1; cuscall0 3173 (dist, b).
        # Verified against the original EDF5 ACs (Backup_Original_ACs) and the
        # native EDF6 ports (EDF5_NEW_SCRIPT) which both render the pair as a
        # single SetAiObjectDirection_Object(obj, GetPlayerObjectID(target), dist, b).
        nxt = []
        j = idx + 1
        while len(nxt) < 3 and j < len(items):
            if items[j][0] == "inst":
                nxt.append(items[j][1])
            j += 1
        if (len(nxt) == 3
                and nxt[0].mnemonic == "push"
                and re.fullmatch(r"-?\d+(\.\d+)?f?", nxt[0].operand.split()[0])
                and nxt[1].mnemonic == "push"
                and nxt[1].operand.split()[0] in ("0", "1")
                and nxt[2].mnemonic.startswith("cuscall")
                and nxt[2].operand.split()[0] == "3173"):
            target = team
            target_expr = target
            if re.fullmatch(r"0(\.0+)?f?", target):
                target_expr = f"GetPlayerObjectID({target})"
            dist = nxt[0].operand.split()[0]
            b = to_bool_expr(nxt[1].operand.split()[0])
            line = f"SetAiObjectDirection_Object({obj}, {target_expr}, {dist}, {b});"
            out.append(ind() + line)
            add_diagnostic(
                ctx, "info", "team", func_name, inst.raw,
                f"1004+3173 compound mapped to {line}", inst.line_no, line)
            return j - idx - 1
        add_diagnostic(
            ctx, "error", "team", func_name, inst.raw,
            f"team assignment for {obj} -> {team} is pending same-mission evidence",
            inst.line_no)
        return 0
    elif op == "2201":
        obj = pop_arg()
        out.append(ind() + f"SetDropBoatDrop({obj});")
        return 0
    elif op == "2100":
        active = pop_arg(); interval = pop_arg(); rate = pop_arg(); hp = pop_arg()
        count = pop_arg(); sgo = pop_arg(); slot = pop_arg(); gen = pop_arg()
        out.append(ind() + f"{gen}.SetEnemyGenerator({slot}, {sgo}, {count}, {hp}, {rate}, {interval}, {to_bool_expr(active)});")
        return 0
    elif op == "2101":
        active = pop_arg(); rate = pop_arg(); hp = pop_arg(); count = pop_arg()
        sgo = pop_arg(); slot = pop_arg(); car = pop_arg()
        out.append(ind() + f"{car}.SetInstantEnemyGenerator({slot}, {sgo}, {count}, {hp}, {rate}, {to_bool_expr(active)});")
        return 0
    elif op == "3000":
        obj = pop_arg()
        out.append(ind() + f"DeleteObject({obj});")
        return 0
    elif op == "3001":
        obj = pop_arg()
        out.append(ind() + f"DeleteSquad({obj});")
        return 0
    elif op == "3100":
        speed = pop_expected("float"); obj = pop_expected("obj")
        # Official EDF5_NEW_SCRIPT ports consistently lower 3100 through the
        # global helper, even though native EDF6 also exposes method forms.
        out.append(ind() + f"SetAiMoveSpeed({obj}, {speed});")
        return 0
    elif op == "3101":
        route = pop_arg(); obj = pop_expected("obj")
        out.append(ind() + f"SetAiRoute({obj}, {route});")
        return 0
    elif op == "3102":
        path = pop_arg(); obj = pop_arg()
        # EDF5 3102 is SetAiPath, not another SetAiRoute variant (paired M080).
        out.append(ind() + f"SetAiPath({obj}, {path});")
        return 0
    elif op == "3018":
        # Exact-pair oracle: object invincibility toggle.
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetObjectInvincible({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3019":
        # SetObjectDurability(obj, value) — set HP cap
        v = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetObjectDurability({obj}, {v});")
        return 0
    elif op == "3020":
        v = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetObjectDurabilityMin({obj}, {v});")
        return 0
    elif op == "3021":
        # Exact EDF5_NEW_SCRIPT pairs: source 3021 is the object damage-event
        # ignore toggle, not an encounter activation call.
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetIgnoreDamageEventMode({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3022":
        # Exact pairs show one source argument and one EDF6 SetEncount call.
        # Do not consume an unrelated lower stack value.
        obj = pop_arg()
        out.append(ind() + f"SetEncount({obj});")
        return 0
    elif op == "3023":
        team = pop_arg()
        if team == "1":
            out.append(ind() + "SendTeamEncount(TEAM_ID_ENEMY);")
        else:
            omit("error", "team",
                 f"3023 has only been verified for EDF5 team id 1; got {team}")
        return 0
    elif op == "3024":
        r = pop_arg(); obj = pop_arg()
        out.append(ind() + f"{obj}.SetEncountReportRadius({r});")
        return 0
    elif op == "3025":
        # EDF4.1 compatibility: canonical BVM 3025 scales CURRENT durability only.
        # SetObjectDurability/SetDurability are not equivalent because they also
        # scale max durability. The bundle-scoped EDF41MissionCommands patch
        # registers this exact current-only helper against canonical EDF6.dll.
        percent = pop_arg(); obj = pop_arg()
        out.append(ind() + f"EDF41_MultiplyObjectHealth({obj}, {percent});")
        return 0
    elif op == "3026":
        v = pop_arg(); obj = pop_arg()
        out.append(ind() + f"{obj}.SetAutoResurrection({to_bool_expr(v)});")
        return 0
    elif op == "3051":
        # Legacy SetObjectNeutral(Object). EDF6 exposes the equivalent team
        # assignment through SetTeamID / TEAM_ID_NEUTRAL.
        obj = pop_expected("obj")
        out.append(ind() + f"SetTeamID({obj}, TEAM_ID_NEUTRAL);")
        return 0
    elif op == "3029":
        point = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetObjectPosition({obj}, {point});")
        return 0
    elif op == "3030":
        out.append(ind() + f"PlayerIgnoreDamageEventMode({to_bool_expr(pop_arg())});")
        return 0
    elif op == "3031":
        out.append(ind() + f"PlayerStealthMode({to_bool_expr(pop_arg())});")
        return 0
    elif op == "3040":
        # SetAiVehicleAttack(obj, bool) — enable/disable vehicle AI attack
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiVehicleAttack({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3041":
        # SetAiVehicleTacticsMode(obj, bool) — enable/disable tactics mode
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiVehicleTacticsMode({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3042":
        # SetAiVehicleIgnoreShutterEdge(obj, bool)
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiVehicleIgnoreShutterEdge({obj}, {to_bool_expr(b)});")
        return 0
    elif op in ("3052", "3053"):
        b = pop_arg()
        team = {
            "1": "TEAM_ID_ENEMY",
            "2": "TEAM_ID_FRIEND",
            "3": "TEAM_ID_NEUTRAL",
        }.get(b, b)
        if op == "3052":
            # Exact EDF5_NEW_SCRIPT pairs (e.g. M003/M008/M034_5/M081)
            # establish source 3052 as SetObjectTeam / EDF6 SetTeamID.
            obj = pop_arg()
            out.append(ind() + f"SetTeamID({obj}, {team});")
            return 0
        else:
            expr = f"GetTeamObjectCount({team})"
    elif op == "3105":
        # SetAiEncountRouteCancel(obj, bool)
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiEncountRouteCancel({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3106":
        mask = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetHumanControlMaskFlags({obj}, {mask});")
        return 0
    elif op == "3107":
        # Exact-pair oracle: human explosion knockdown toggle.
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"EnableHumanExplosionDown({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3110":
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiNavMesh_IgnoreShutterEdge({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3111":
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiNavMesh_CostModifierEnable({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3112":
        # EDF5 writes this float into navigator/state +0x78.  For the sole
        # shipping use (M005, g_sergent, 1.0f), source state is already 1.0f;
        # EDF6's corresponding legacy opcode consumes Object+float and is a
        # runtime no-op, and the official M005 port omits the operation.
        # Preserve source provenance without inventing an AngelScript API.
        value = pop_arg(); obj = pop_arg()
        out.append(ind() + f"/* EDF5_CUSCALL:0:3112 — EDF6 runtime no-op ({obj}, {value}) */")
        return 0
    elif op == "3108":
        # 12/12 exact-pair occurrences map to the EDF6 soldier battle-speed
        # multiplier helper (the target API itself spells "Speel").
        speed = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetSoldierBattleMoveSpeelMultiply({obj}, {speed});")
        return 0
    elif op == "3113":
        # SetAiNavMesh_StraightMode(obj, bool)
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiNavMesh_StraightMode({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3150":
        # SetAiFormationRadius(obj, float) — squad formation radius
        r = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiFormationRadius({obj}, {r});")
        return 0
    elif op == "3151":
        # SetAiAutoFollow(obj, bool) — set AI to auto-follow player
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiAutoFollow({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3152":
        # RecruitObject(leader, follower) = SetAiFollow(leader, follower)
        follower = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiFollow({obj}, {follower});")
        return 0
    elif op == "3170":
        # FixObjectAiPosition(obj, bool) — fix/unfix AI object position
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"FixObjectAiPosition({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3171":
        # Native EDF6 exposes this as an Object method.
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"{obj}.FixAiDirection({to_bool_expr(b)});")
        return 0
    elif op == "3174":
        # ClearAiObjectDirection(obj, bool) — clear AI direction lock
        b = pop_arg(); obj = pop_arg()
        out.append(ind() + f"ClearAiObjectDirection({obj}, {to_bool_expr(b)});")
        return 0
    elif op == "3200":
        a = pop_arg(); obj = pop_arg()
        out.append(ind() + f"{obj}.Action({a});")
        return 0
    elif op == "3201":
        # Shipping141: 27/27 occurrences (M053/M055) are SpiderNet capture
        # transactions.  Native EDF6 M046 uses Object::Capture(Object) for the
        # same SpiderNet -> soldier relationship.  This opcode is distinct from
        # 3200 Action(int); do not fall back to Action based on inferred type.
        captured = pop_expected("obj"); obj = pop_expected("obj")
        out.append(ind() + f"{obj}.Capture({captured});")
        return 0
    elif op == "3202":
        # SetObjectDestroy(id) = ObjectSuicide(obj) in EDF6
        obj = pop_arg()
        out.append(ind() + f"ObjectSuicide({obj});")
        return 0
    elif op == "3172":
        b = pop_arg(); dist = pop_arg(); point = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiObjectDirection_Point({obj}, {point}, {dist}, {to_bool_expr(b)});")
        return 0
    elif op == "3173":
        b = pop_arg(); dist = pop_arg(); target = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetAiObjectDirection_Object({obj}, {target}, {dist}, {to_bool_expr(b)});")
        return 0
    elif op == "3300":
        # EDF5 GetPartsObject(obj, partsIndex, groupIndex), returning the
        # deployed unit of a transport/mothership part.  A destination store
        # slot is often pushed before the object; it stays below the call
        # args and is consumed by the following store.  Verified against the
        # native EDF5/EDF6 M079 (`transporter.GetPartsObject(0, 0)`) and the
        # DM016 mother-ship deploy.
        group = pop_arg(); part = pop_arg(); obj = pop_arg()
        expr = f"{obj}.GetPartsObject({part}, {group})"
    elif op == "3301":
        # EDF5 GetPartsObjectCount(Object,int) -> int.
        flags = pop_expected("int"); obj = pop_arg()
        expr = f"GetPartsObjectCount({obj}, {flags})"
    elif op == "3400":
        # obj.Follower(int N) — returns the Nth follower of a squad (stored by next store)
        n = pop_arg(); obj = pop_arg()
        expr = f"{obj}.Follower({n})"
    elif op == "3450":
        # EDF5 native 3450 -> game object's search radius (+0x2E0), EDF6
        # native BVM -> +0x470.  EDF6 AngelScript exposes NO stock function
        # for this property; the bundled EDF41 compatibility DLL now registers
        # a separate resolver-backed helper. Never alias this to the native
        # SetEncountReportRadius/3024 or SetAiFormationRadius/3150 methods.
        dist = pop_expected("float"); obj = pop_expected("obj")
        out.append(ind() + f"EDF41_SetAiSearchRadius({obj}, {dist}); /* EDF5_CUSCALL:0:3450 */")
        return 0
    elif op == "1200":
        # DispRouteGuideToObject(obj, float) — show route guide arrow above object
        v = pop_arg(); obj = pop_arg()
        out.append(ind() + f"DispRouteGuideToObject({obj}, {v});")
        return 0
    elif op == "36":
        expr = f"Dialog_Notification({pop_arg()})"
    elif op == "35":
        out.append(ind() + f"Dialog_Message({pop_arg()});")
        return 0
    elif op == "250":
        # Exact-pair oracle: source 250 is FlagOn(flag). ResetTimer is 201.
        flag = pop_arg()
        out.append(ind() + f"FlagOn({flag});")
        return 0

    # Voice / talk
    elif op == "4100":
        out.append(ind() + "TalkBegin();")
        return 0
    elif op == "4101":
        out.append(ind() + "TalkEnd();")
        return 0
    elif op == "4102":
        delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg()); obj = pop_arg()
        out.append(ind() + f"Talk_AddSingle({obj}, {voice}, {anim}, {delay});")
        return 0
    elif op == "4103":
        delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg()); soldier_sv = pop_sv()
        if soldier_sv.k == "obj":
            # Exact-pair 4103 normally lowers to Talk_AddSingleSoldier(index,...).
            # Some legacy source BVMs (shipping M038) carry an actual squad Object
            # in that slot. EDF6 rejects Object for Talk_AddSingleSoldier, while
            # native EDF6 exposes Talk_AddSingle(Object,...), preserving the
            # object-speaker semantics. Keep this as a narrow ABI-compatibility
            # adaptation, not a redefinition of scalar/index-form 4103.
            out.append(ind() + f"Talk_AddSingle({soldier_sv.t}, {voice}, {anim}, {delay});")
        else:
            mark_value_kind(ctx, func_name, soldier_sv, "int")
            out.append(ind() + f"Talk_AddSingleSoldier({soldier_sv.t}, {voice}, {anim}, {delay});")
        return 0
    elif op == "4104":
        # Exact signature match in canonical EDF6 AngelScript:
        # Talk_AddSoldiers(int,string,string,float,float).
        spacing = pop_expected("float"); delay = pop_expected("float")
        anim = pop_arg(); voice = voice_cue(pop_arg()); count = pop_expected("int")
        out.append(ind() + f"Talk_AddSoldiers({count}, {voice}, {anim}, {delay}, {spacing});")
        return 0
    elif op == "4105":
        delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg())
        follower = pop_arg(); obj = pop_arg()
        out.append(ind() + f"Talk_AddSingleFollower({obj}, {follower}, {voice}, {anim}, {delay});")
        return 0
    elif op == "4106":
        spread = pop_arg(); delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg())
        count = pop_arg(); obj = pop_arg()
        out.append(ind() + f"Talk_AddFollowers({obj}, {count}, {voice}, {anim}, {delay}, {spread});")
        return 0
    elif op == "4107":
        mask = pop_arg(); delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg()); soldier = pop_arg()
        out.append(ind() + f"Talk_AddSingleSoldier2({soldier}, {voice}, {anim}, {delay}, {mask});")
        return 0
    elif op == "4110":
        spread = pop_arg(); delay = pop_arg(); anim = pop_arg(); voice = voice_cue(pop_arg()); count = pop_arg()
        out.append(ind() + f"Talk_AddEnemies({count}, {voice}, {anim}, {delay}, {spread});")
        return 0
    elif op == "4120":
        anim = pop_arg(); obj = pop_arg()
        out.append(ind() + f"AppealAnimation({obj}, {anim});")
        return 0
    elif op == "4121":
        anim = pop_arg(); obj = pop_arg()
        out.append(ind() + f"AppealAnimation_Loop({obj}, {anim});")
        return 0
    elif op == "4122":
        obj = pop_arg()
        out.append(ind() + f"AppealAnimationEnd({obj});")
        return 0
    # Map objects / groups
    elif op == "3500":
        group = pop_arg() if stack else ""
        if group:
            mark_symbol_kind(ctx, group, "int")
            out.append(ind() + f"AddGroupObjectBegin({group});")
        else:
            out.append(ind() + "AddGroupObjectBegin();")
        return 0
    elif op == "3501":
        out.append(ind() + "AddGroupObjectEnd();")
        return 0
    elif op in ("102", "103", "104"):
        a = pop_arg()
        map_destroy = {
            "102": "MapObjectDestroy",
            "103": "MapObjectDestroy2",
            "104": "MapObjectDestroy3",
        }[op]
        out.append(ind() + f"{map_destroy}({a});")
        return 0
    elif op == "105":
        flags = pop_arg()
        shape = pop_arg()
        out.append(ind() + f"MapObjectDestroy4({shape}, {flags});")
        return 0
    elif op == "110":
        a = pop_arg()
        out.append(ind() + f"MapObjectInvincible({a});")
        return 0
    elif op == "421":
        t = pop_arg(); s = pop_arg()
        out.append(ind() + f"LookCameraToArea({s}, {t});")
        return 0
    elif op == "2203":
        dist = pop_arg(); route = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetDropBoatAutoCruise({obj}, {route}, {dist});")
        return 0
    elif op in ("4200", "4201"):
        delay = pop_arg(); vid = pop_arg()
        out.append(ind() + f"RadioVoice({vid}, {delay});")
        return 0
    elif op == "5030":
        sound = pop_arg(); spawn = pop_arg()
        out.append(ind() + f"EventSe({spawn}, {sound});")
        return 0
    elif op == "350":
        preset = pop_arg()
        out.append(ind() + f"PlaySe({preset});")
        return 0
    elif op == "4000":
        # Direct EDF5 4000 is the one-argument voice playback call. In the
        # exact M015_2 pair all five direct AE* occurrences lower 5/5 to
        # Voice(string), not PlaySe. The ubiquitous RadioVoice helper has its
        # own wrapper and is eliminated before this direct opcode path.
        s = pop_arg()
        out.append(ind() + f"Voice({s});")
        return 0
    elif op in ("4004", "4005"):
        helper = "EnableAiRandomTalk" if op == "4004" else "DisableAiRandomTalk"
        out.append(ind() + f"{helper}();")
        return 0
    elif op == "4002":
        out.append(ind() + "WaitVoice();")
        return 0
    elif op == "4006":
        # SetChatter(obj, bool) in EDF5 was renamed to SetCharacterRandomTalk in EDF6
        canTalk = pop_arg(); obj = pop_arg()
        out.append(ind() + f"SetCharacterRandomTalk({obj}, {to_bool_expr(canTalk)});")
        return 0
    elif op == "4010":
        mode = pop_arg()
        if mode == "8":
            # Supersedes the old R20 guess 4010(8)->SetUndergroundSoundReverve.
            # Exact M027/M028/M029 pairs show both calls independently:
            # SetUndergroundSoundReverve comes from the source wrapper around
            # cuscall1 160, while 4010(8) is TalkCondition(UNDERGROUND).
            out.append(ind() + "TalkCondition(TALK_CONDITION_UNDERGROUND);")
        else:
            omit("error", "talk", f"4010 is only verified for source mode 8; got {mode}")
        return 0
    elif op == "4011":
        # Native EDF6 proof: AngelScript `TalkProgress(float)` is registered
        # through wrapper 0x1BAFD0, which tail-calls the exact same engine
        # setter 0x5DD3D0 used by BVM native 4011.
        out.append(ind() + f"TalkProgress({pop_expected('float')});")
        return 0

    # BGM / timing / camera
    elif op == "300":
        song = pop_arg()
        out.append(ind() + f"Bgm({song});")
        return 0
    elif op == "301":
        t = pop_arg()
        out.append(ind() + f"StopBgm({t});")
        return 0
    elif op == "302":
        time = pop_arg(); song = pop_arg()
        out.append(ind() + f"CrossFadeBgm({song}, {time});")
        return 0
    elif op == "303":
        # Exact EDF5_NEW_SCRIPT pairs: M007/M024/M029, 5/5 calls.
        # Source pushes (song, fade_time, start_offset) and EDF6 preserves all
        # three through Bgm2; the historical Bgm(song) lowering lost semantics.
        start_offset = pop_arg(); fade_time = pop_arg(); song = pop_arg()
        out.append(ind() + f"Bgm2({song}, {fade_time}, {start_offset});")
        return 0
    elif op == "304":
        # REFERENCE_ASSISTED: the only source occurrence is M098
        #   push song; push 1.0; push 9.0; cuscall0 304
        # and the independent EDF5_NEW_SCRIPT M098 port emits
        #   CrossFadeBgm(song, 9.0).
        # No 44-pair exact oracle contains 304, so retain provenance explicitly.
        crossfade_time = pop_arg(); legacy_mode = pop_arg(); song = pop_arg()
        out.append(ind() + f"CrossFadeBgm({song}, {crossfade_time});")
        add_diagnostic(ctx, "info", "api-reference-assisted", func_name, inst.raw,
                       f"cuscall0 304 lowered from sole M098 reference pair; legacy mode {legacy_mode} elided",
                       inst.line_no)
        return 0
    elif op == "200":
        d = pop_arg()
        out.append(ind() + f"Wait({d});")
        return 0
    elif op == "201":
        timer_id = pop_arg()
        out.append(ind() + f"ResetTimer({timer_id});")
        return 0
    elif op == "9":
        progress = pop_arg()
        add_diagnostic(ctx, "info", "vm-scaffold", func_name, inst.raw,
                       f"cuscall0 9 VM progress/resume fraction elided ({progress})",
                       inst.line_no)
        return 0
    elif op in ("800", "801"):
        quake_scale = pop_arg()
        size_duration = pop_arg()
        spawn = pop_arg()
        effect = "Quake" if op == "801" else "Explosion"
        out.append(ind() + f"{effect}({spawn}, {size_duration}, {quake_scale});")
        return 0
    elif op == "420":
        time = pop_arg(); dist = pop_arg(); z = pop_arg(); y = pop_arg(); x = pop_arg(); obj = pop_expected("obj")
        out.append(ind() + f"LookCameraToObject({obj}, {x}, {y}, {z}, {dist}, {time});")
        return 0

    # Lights & Scene effects / Environment
    elif op == "5000":
        name = pop_arg()
        out.append(ind() + f"EventLightTool_AddPointLightGroup({name});")
        return 0
    elif op == "5001":
        depth = pop_arg()
        brightness = pop_arg()
        mask = pop_arg()
        name = pop_arg()
        out.append(ind() +
                   f"EventLightTool_AddSpotLightGroup({name}, {mask}, {brightness}, {depth});")
        return 0
    elif op == "5010":
        b = pop_arg(); g = pop_arg(); r = pop_arg(); name = pop_arg()
        out.append(ind() + f"EventLightTool_SetLightGroupColor({name}, {r}, {g}, {b});")
        return 0
    elif op == "5012":
        v = pop_arg()
        out.append(ind() + f"EventLightTool_EnvMode({v});")
        return 0
    elif op == "5013":
        args = [pop_arg() for _ in range(min(6, len(stack)))]
        args.reverse()
        if len(args) != 6:
            omit("warning", "lighting", f"5013 malformed argument count ({', '.join(args)})")
        else:
            # Shipping141 source enum -> EDF6 EventLight constant mapping.
            # Exact source/official-port evidence covers every selector emitted by
            # shipping141; unobserved selectors remain fail-closed.
            fade_name = {
                "0": "EVENT_LIGHT_ENV_FADE_LIGHT0_COLOR",
                "1": "EVENT_LIGHT_ENV_FADE_LIGHT0_SPECULAR_COLOR",
                "3": "EVENT_LIGHT_ENV_FADE_LIGHT1_COLOR",
                "4": "EVENT_LIGHT_ENV_FADE_LIGHT1_SPECULAR_COLOR",
                "6": "EVENT_LIGHT_ENV_FADE_LIGHT2_COLOR",
                "7": "EVENT_LIGHT_ENV_FADE_LIGHT2_SPECULAR_COLOR",
                "9": "EVENT_LIGHT_ENV_FADE_LIGHT3_COLOR",
                "10": "EVENT_LIGHT_ENV_FADE_LIGHT3_SPECULAR_COLOR",
                "12": "EVENT_LIGHT_ENV_FADE_AMBIENT_COLOR",
                "13": "EVENT_LIGHT_ENV_FADE_FOG_DISTANCE",
                "14": "EVENT_LIGHT_ENV_FADE_FOG_COLOR",
                "15": "EVENT_LIGHT_ENV_FADE_FOG_BG_APPLY",
            }.get(args[0])
            if fade_name is None:
                omit("error", "lighting",
                     f"5013 unverified EventLightEnvFadeType {args[0]}")
            else:
                args[0] = fade_name
                out.append(ind() + f"EventLightTool_EnvFadeAnimation({', '.join(args)});")
        return 0
    elif op == "5015":
        args = [pop_arg() for _ in range(min(2, len(stack)))]
        args.reverse()
        if len(args) != 2:
            omit("warning", "lighting", f"5015 malformed argument count ({', '.join(args)})")
        else:
            # Strongly reconciled from the official EDF6 EventLight API signature
            # and the historical M000/M001 restoration sequence.
            out.append(ind() + f"EventLightTool_RevertAllEnvFadeAnimation({', '.join(args)});")
        return 0
    elif op == "5011":
        v3 = pop_arg(); v2 = pop_arg(); v1 = pop_arg(); v0 = pop_arg()
        animation = pop_arg(); name = pop_arg()
        out.append(ind() +
                   f"EventLightTool_AddLightGroupAnimation({name}, {animation}, {v0}, {v1}, {v2}, {v3});")
        return 0
    elif op == "5014":
        duration = pop_arg(); weight = pop_arg(); fade_type = pop_arg()
        # Exact M020_5 oracle: all six source 5014 calls map one-for-one to
        # EventLightTool_RevertEnvFadeAnimation(type, weight, duration).
        # Exact M020_5 source↔official pair: source enum 13 maps to
        # FOG_DISTANCE and source enum 15 maps to FOG_BG_APPLY.
        fade_name = {
            "13": "EVENT_LIGHT_ENV_FADE_FOG_DISTANCE",
            "15": "EVENT_LIGHT_ENV_FADE_FOG_BG_APPLY",
        }.get(fade_type)
        if fade_name is None:
            omit("error", "lighting",
                 f"5014 unverified EventLightEnvFadeType {fade_type}")
        else:
            out.append(ind() +
                       f"EventLightTool_RevertEnvFadeAnimation({fade_name}, {weight}, {duration});")
        return 0
    elif op == "5020":
        z = pop_arg(); y = pop_arg(); x = pop_arg()
        out.append(ind() + f"EventLightTool_RotateLightDirection({x}, {y}, {z});")
        return 0
    elif op == "5150":
        duration = pop_arg(); weight = pop_arg()
        out.append(ind() + f"SceneEffect_StartFade({weight}, {duration});")
        return 0

    # Gunship / Demo effects / Misc
    elif op in ("1140", "1141"):
        angle = pop_expected("float"); sgo = pop_arg(); radius = pop_expected("float"); target = pop_arg()
        out.append(ind() + f"AirStrike2({target}, {radius}, {sgo}, {angle});")
        return 0
    elif op == "1024":
        vehicle = pop_arg()
        out.append(ind() + f"RideVehicle({vehicle});")
        return 0
    elif op == "1027":
        obj = pop_arg()
        out.append(ind() + f"SetupVehicle({obj});")
        return 0
    elif op == "1028":
        enabled = pop_arg(); obj = pop_arg()
        out.append(ind() + f"{obj}.Vehicle_SetRideEnable({to_bool_expr(enabled)});")
        return 0
    elif op == "1100":
        mode = pop_arg()
        weapon_condition = {
            "0": "WEAPON_CONDITION_NORMAL",
            "1": "WEAPON_CONDITION_NO_SUPPORT",
            "2": "WEAPON_CONDITION_FORCE_ENABLE",
        }.get(mode)
        if weapon_condition is None:
            omit("error", "weapon", f"1100 unverified WeaponCondition value {mode}")
        else:
            # Canonical EDF6 enum registration proves ordinals 0/1/2; mode 2
            # is independently confirmed by the official EDF5->EDF6 M091 pair.
            out.append(ind() + f"SetWeaponCondition({weapon_condition});")
        return 0
    elif op == "910":
        out.append(ind() + "DeleteMob();")
        return 0
    elif op == "1301":
        out.append(ind() + "SetFullLightWeightMode();")
        return 0
    elif op == "1050":
        omit("warning", "omission", "cuscall0 1050 operation is omitted")
        return 0

    # Weather / scene effects
    elif op == "5100":
        expr = None
        args = [pop_arg() for _ in range(13)]
        omit("warning", "effect",
             f"5100 snow effect remains unverified ({', '.join(reversed(args))})")
        return 0
    elif op == "5101":
        args = [pop_arg() for _ in range(13)]
        omit("warning", "effect",
             f"5101 rain effect remains unverified ({', '.join(reversed(args))})")
        return 0
    elif op == "5102":
        args = [pop_arg() for _ in range(10)]
        omit("warning", "effect",
             f"5102 dust effect remains unverified ({', '.join(reversed(args))})")
        return 0
    elif op == "5103":
        args = [pop_arg() for _ in range(10)]
        omit("warning", "effect",
             f"5103 fog effect remains unverified ({', '.join(reversed(args))})")
        return 0

    # UI
    elif op == "30":
        a = pop_arg()
        expr = f"CreateUi({a})"
    elif op == "31":
        a = pop_arg()
        out.append(ind() + f"CloseUi({a});")
        return 0
    elif op == "39":
        a = pop_arg()
        expr = f"CreateUI_File({a})"
    elif op == "50":
        t = pop_arg(); ftype = pop_arg(); uid = pop_arg()
        fade_type = {"3": "FADE_CONTROL_IN_TO_OUT",
                     "2": "FADE_CONTROL_OUT_TO_IN"}.get(ftype)
        if fade_type is None:
            omit("error", "api",
                 f"cuscall0 50 fade type {ftype} has no native mapping",
                 f"// OMITTED fade 50({uid}, {ftype}, {t})")
        else:
            out.append(ind() + f"FadeUiControl({uid}, {fade_type}, {t});")
        return 0
    elif op == "51":
        a = pop_arg()
        out.append(ind() + f"WaitFadeUiComplete({a});")
        return 0
    elif op == "52":
        enabled = pop_arg()
        out.append(ind() + f"SetEnablePause({to_bool_expr(enabled)});")
        return 0
    elif op == "33":
        a = pop_arg()
        omit("warning", "omission", f"cuscall0 33 result state is omitted ({a})")
        return 0
    elif op == "3":
        a = pop_arg()
        omit("warning", "omission", f"cuscall0 3 mission result code is omitted ({a})")
        return 0
    elif op == "38":
        a3 = pop_arg(); a2 = pop_arg(); a1 = pop_arg(); a0 = pop_arg()
        omit("warning", "omission",
             f"cuscall0 38 dialog/UI operation is omitted ({a0}, {a1}, {a2}, {a3})")
        return 0
    elif op == "1":
        # Exact EDF5_NEW_SCRIPT pairs M020_5/M080/M081 preserve this call as
        # TestDrawText(text). Full 145-corpus audit finds 15/15 arguments are
        # strings (e.g. "EndFunction", "FOG 300"), so the old decompiler
        # label "Pop()" and comment-only discard lowering were incorrect.
        text = pop_arg()
        out.append(ind() + f"TestDrawText({text});")
        return 0
    else:
        emitted = f"// UNHANDLED OPCODE: cuscall0 {op}"
        add_diagnostic(
            ctx, "error", "opcode", func_name, inst.raw,
            f"unhandled cuscall0 {op}", inst.line_no, emitted)
        out.append(ind() + emitted)
        return 0

    if expr:
        # These EDF5 custom calls are source-void group transactions. Across the
        # full 145-mission corpus none of their results is consumed by
        # store/storeabs/storerel/cvtstore/pop; decompiler comments explicitly
        # mark core members such as 2002 as void. Some EDF6 helpers happen to
        # return ObjectGroup, but that target return value must not be invented
        # as a live EDF5 VM stack value. Doing so lets it leak underneath later
        # arguments and be consumed by unrelated operations (M020/M080 2006).
        source_void_group_ops = {
            # Source bvm_model.py declares 1012 as `void CreateFriendGroup`.
            # Its EDF6 helper may return ObjectGroup, but stacking that
            # target-only return postpones the source call until flush_pending
            # and can reorder friendly creation after a later CreateFriend.
            "1012",
            "2002", "2003", "2004", "2005", "2006", "2007", "2008",
            "2009", "2010", "2020", "2021", "2022",
        }
        if op in source_void_group_ops:
            out.append(ind() + expr + ";")
            return 0
        expr_kind = expression_kind(expr)
        stack.append(StackValue(expr, expr_kind, inst.line_no,
                                pending_expr=True))
    return 0


def make_factor(ctx, op, stack, out, ind, func_name=""):
    """Return a Factor expression for event-factor cuscalls, else None."""
    
    def to_bool_expr(val):
        if val in ("1", "1.0", "1.0f", "1.000000", "true", "True"): return "true"
        if val in ("0", "0.0", "0.0f", "0.000000", "false", "False"): return "false"
        return f"({val} != 0)"
    def pop_sv(default="0"):
        return pop_val(stack, default)
    def pop_arg(default="0"):
        return pop_sv(default).t
    def pop_expected(kind, default="0"):
        value = pop_sv(default)
        mark_value_kind(ctx, func_name, value, kind)
        return value.t

    def team_const(t):
        if t.strip() in ("1", "TEAM_ID_ENEMY"):
            return "TEAM_ID_ENEMY"
        if t.strip() in ("2", "TEAM_ID_FRIEND"):
            return "TEAM_ID_FRIEND"
        if t.strip() in ("0", "TEAM_ID_NEUTRAL"):
            return "TEAM_ID_NEUTRAL"
        return t

    if op == "9000":
        return f"e.Factor_Wait({pop_arg()})"
    if op == "9001":
        dur = pop_arg(); flag = pop_arg()
        return f"e.Factor_Timer({flag}, {dur})"
    if op == "9002":
        return f"e.Factor_WaitNC({pop_arg()})"
    if op == "9100":
        return f"e.Factor_AllEnemyDestroy({pop_arg()})"
    if op == "9110":
        count = pop_arg(); team = team_const(pop_arg())
        return f"e.Factor_TeamObjectCount({team}, {count})"
    if op == "9111":
        count = pop_expected("int"); parts = pop_expected("int"); obj = pop_arg()
        return f"e.Factor_ObjectPartsCount({obj}, {parts}, {count})"
    if op == "9112":
        count = pop_arg(); team = team_const(pop_arg()); shape = pop_arg()
        return f"e.Factor_AreaTeamObjectCount({shape}, {team}, {count})"
    if op == "9113":
        count = pop_arg(); team = team_const(pop_arg())
        return f"e.Factor_TeamBigObjectCount({team}, {count})"
    if op == "9114":
        count = pop_arg(); team = pop_arg()
        return f"e.Factor_GeneratorEnemyCount({count})"
    if op == "9115":
        # Canonical EDF6 BVM dispatcher proof: 9115 and 9110 converge on
        # the exact same handler block (0x21310B), consuming the same
        # team/count pair and creating the same factor representation.
        count = pop_arg(); team = team_const(pop_arg())
        return f"e.Factor_TeamObjectCount({team}, {count})"
    if op == "9116":
        # Source stack order is group then count; count is on top at call time.
        c = pop_arg(); g = pop_arg()
        mark_symbol_kind(ctx, g, "int")
        return f"e.Factor_GroupObjectCount({g}, {c})"
    if op == "9117":
        # Exact 44-pair oracle: dedicated group-encounter factor.
        g = pop_arg()
        mark_symbol_kind(ctx, g, "int")
        return f"e.Factor_GroupObjectEncount({g})"
    if op == "9120":
        return f"e.Factor_TeamEncount({team_const(pop_arg())})"
    if op == "9121":
        return f"e.Factor_TeamNotEncount({team_const(pop_arg())})"
    if op == "9050":
        f = pop_arg().strip('"')
        if re.fullmatch(r"-?\d+", f):
            f = f"FLAG_{f}"
        if f and f not in ctx.used_flags:
            ctx.used_flags.append(f)
        return f"e.Factor_FlagOn({f})"
    if op == "9051":
        f = pop_arg().strip('"')
        if re.fullmatch(r"-?\d+", f):
            f = f"FLAG_{f}"
        if f and f not in ctx.used_flags:
            ctx.used_flags.append(f)
        return f"e.Factor_FlagOff({f})"
    if op == "9200":
        v = pop_arg(); o = pop_arg()
        return f"e.Factor_ObjectDurability({o}, {v})"
    if op == "9201":
        return f"e.Factor_ObjectDestroy({pop_arg()})"
    if op == "9202":
        # Exact EDF5_NEW_SCRIPT event oracles that retain this source factor
        # (M020_5 frog03; M029 queen05/frog01) lower it as ObjectEncount,
        # not ObjectDestroy. Other 9202 source branches are simplified out by
        # the official ports, so preserve source semantics via the proven API.
        return f"e.Factor_ObjectEncount({pop_arg()})"
    if op == "9204":
        return f"e.Factor_ObjectAlive({pop_arg()})"
    if op == "9205":
        # Target helper name verified 4/4 in paired M079.
        return f"e.Factor_RideVehicle({pop_arg()})"
    if op == "9300":
        return f"e.Factor_AiMoveEnd({pop_arg()})"
    if op == "9301":
        # Exact EDF5_NEW_SCRIPT pairs preserve the source OrDie semantics.
        return f"e.Factor_AiMoveEndOrDie({pop_arg()})"
    if op == "9310":
        return f"e.Factor_AiFollow({pop_arg()})"
    if op == "9400":
        return f"e.Factor_PlayerAreaIn({pop_arg()})"
    return None


# ----------------------------------------------------------------------------
# Output assembly
# ----------------------------------------------------------------------------

def infer_mission_id(asm_path, text=""):
    """Return a mission folder/id when it is explicit in provenance.

    Mission-local compatibility is allowed only on an exact identity; never
    infer it from generic opcode shape.
    """
    normalized = str(asm_path).replace("\\", "/")
    matches = re.findall(r"(?:^|/)(M\d{3}(?:_\d+)?|DM\d{3}(?:_\d+)?)(?:/|\.|$)", normalized, re.I)
    if matches:
        return matches[-1].upper()
    if "Mission000_Tuto0_WingDiver" in text:
        return "M000"
    return None


def transpile(asm_path, out_path, report_path=None):
    with open(asm_path, "r", encoding="utf-8") as f:
        text = f.read()

    names, blocks = parse_asm(text)
    global_initializers = collect_global_initializers(text, names)
    mission_id = infer_mission_id(asm_path, text)
    wrappers, loc_to_wrapper = resolve_wrappers(blocks)
    wrapper_sigs = collect_wrapper_signatures(blocks, wrappers)
    idx_map = block_index(blocks)
    epilogue_labels = {blk["label"] for blk in blocks if is_epilogue(blk)}

    # ctx is created after a lightweight first transpilation pass gathers the
    # real VM values supplied to typed mission helper wrappers.
    ctx = Ctx(names, wrappers, loc_to_wrapper, blocks, idx_map, epilogue_labels,
              wrapper_sigs=wrapper_sigs, mission_id=mission_id)

    # ---- decide function processing order: Main first, then wrappers ----
    ordered_funcs = []
    if "Main" in wrappers:
        ordered_funcs.append("Main")
    for blk in blocks:
        label = blk["label"]
        if label in wrappers and label != "Main" and label not in ordered_funcs:
            ordered_funcs.append(label)

    regions = []
    wrapper_labels = set(wrappers.keys())
    for fn in ordered_funcs:
        if fn in NEVER_EMIT or fn in SPECIAL_RETURNING_HELPERS:
            continue
        entry = wrappers.get(fn)
        if not entry:
            continue
        regions.append((fn, function_region(blocks, idx_map, entry, wrapper_labels)))

    # ---- event pre-pass ----
    # collect_events() intentionally understands the raw BVM registration ABI,
    # but raw decompilation also contains dormant Func_N state/debug branches.
    # Those branches must not create target event slots merely because their
    # bytecode contains RegisterEvent.  Exact EDF5_NEW_SCRIPT evidence across
    # all 44 paired missions matches the fixed-point graph reachable from Main
    # through ordinary wrapper calls plus RegisterEvent target edges (2214/2214
    # reachable source registrations vs official internal_CreateEvent calls;
    # 19 raw registrations in five missions are unreachable dead code).
    raw_events, _raw_end_funcs = collect_events(regions, loc_to_wrapper)
    region_names = {fn for fn, _items in regions}
    direct_call_edges = {}
    for fn, items in regions:
        callees = set()
        for kind, value in items:
            if kind != "inst" or value.mnemonic != "call":
                continue
            target_loc = value.operand.split()[0] if value.operand else ""
            target_fn = loc_to_wrapper.get(target_loc)
            if target_fn in region_names:
                callees.add(target_fn)
        direct_call_edges[fn] = callees

    reachable_funcs = {"Main"} if "Main" in region_names else set()
    changed = True
    while changed:
        changed = False
        for owner in list(reachable_funcs):
            for target_fn in direct_call_edges.get(owner, ()):
                if target_fn not in reachable_funcs:
                    reachable_funcs.add(target_fn)
                    changed = True
            for event in raw_events:
                if (event.owner == owner and event.target in region_names
                        and event.target not in reachable_funcs):
                    reachable_funcs.add(event.target)
                    changed = True

    events = [event for event in raw_events if event.owner in reachable_funcs]
    _end_funcs = {fn for fn in _raw_end_funcs if fn in reachable_funcs}

    # Do not transpile dormant compiler-generated Func_N event regions.
    # Ordinary named helpers are different: they are part of the source
    # function/export table and exact official ports preserve such helpers even
    # when there is no internal call edge (e.g. FadeMainLight in M001/M020_5).
    # Corpus audit found no unreachable named helper that owns RegisterEvent,
    # so event ownership can remain reachability-filtered while helper bodies
    # are retained.
    regions = [
        (fn, items) for fn, items in regions
        if fn in reachable_funcs or not re.fullmatch(r"Func_\d+", fn)
    ]

    # One EDF6 event-state slot belongs to one source target handler, not to
    # one RegisterEvent transaction.  The same Func_N may be armed repeatedly
    # with different factors; every such registration must point to the same
    # generated wrapper/state.  Across all 44 exact EDF5_NEW_SCRIPT pairs, the
    # number of unique reachable source targets equals official MAX_EVENT_ID
    # exactly (2106/2106), while there are 2214 registration transactions.
    # IDs are assigned on first registration, in registration order.
    target_event_ids = {}
    event_slots = {}
    for e in events:
        if e.target not in target_event_ids:
            event_id = len(target_event_ids) + 1
            target_event_ids[e.target] = event_id
            event_slots[event_id] = e.target
        e.id = target_event_ids[e.target]
    max_event_id = len(target_event_ids) if target_event_ids else 1
    event_id_mode = "unique target / first-registration order"

    # Binary-confirmed source event contract (EDF5 BVM + EDF6 BVM/AS scheduler):
    # source multi==1 lowers to EVENT_TYPE_ASYNC; otherwise EVENT_TYPE_SYNC.
    # Native EDF6 AS test missions independently show that ASYNC handlers omit
    # the WaitVoice/GetTalkers + game/voice synchronization shell and execute
    # game usercode directly.  Official EDF5_NEW_SCRIPT ports may deliberately
    # author different EVENT_TYPE choices (notably M035); those port-level
    # deviations must not override recoverable source semantics.  A generated
    # target has one handler/state slot, so mixed source modes fail closed.
    event_modes_by_target = {}
    for _event in events:
        _mode = "ASYNC" if source_event_is_async(_event.multi) else "SYNC"
        _prev = event_modes_by_target.get(_event.target)
        if _prev is not None and _prev != _mode:
            add_diagnostic(
                ctx, "error", "event", _event.owner, _event.source,
                f"event target {_event.target} mixes {_prev}/{_mode} registration modes",
                _event.source_line)
        event_modes_by_target[_event.target] = _mode

    def event_name(e):
        return f"__{e.id:04X}_game_event"

    events_by_owner = {}
    for e in events:
        events_by_owner.setdefault(e.owner, []).append(e)
    event_by_target = set(event_slots.values())

    # ---- wrapper ABI inference pass ----
    # Seed source-typed placeholders so helper prologues consume the correct
    # arity even before target Object-vs-int kinds are known.  The only output
    # retained from this pass is the real argument evidence at call sites.
    probe_ctx = Ctx(names, wrappers, loc_to_wrapper, blocks, idx_map, epilogue_labels,
                    wrapper_sigs=wrapper_sigs, mission_id=mission_id)
    seed_global_initializer_kinds(probe_ctx, global_initializers)
    # The ABI probe must never mutate the production EventSpec graph.
    # transpile_body() attaches factors to EventSpec instances while walking
    # RegisterEvent/factor opcodes; sharing events_by_owner across the probe and
    # final pass would append every factor twice.  Deep-copy the event graph for
    # the probe so only call-argument evidence escapes this pass.
    import copy
    probe_events_by_owner = copy.deepcopy(events_by_owner)
    for fn, items in regions:
        sig = wrapper_sigs.get(fn)
        params = []
        if sig is not None:
            params = [{
                "name": f"arg_{i + 1}",
                "kind": source_type_kind(t),
                "source_type": t,
                "as_type": kind_to_as_type(source_type_kind(t)),
            } for i, t in enumerate(sig["param_source_types"])]
        transpile_body(probe_ctx, fn, items, probe_events_by_owner,
                       lambda e: event_name(e), function_params=params)

    wrapper_param_specs = infer_wrapper_parameter_specs(
        wrapper_sigs, probe_ctx.function_call_args)
    wrapper_return_kinds = {}
    region_by_name = {fn: items for fn, items in regions}
    for fn, sig in wrapper_sigs.items():
        if sig.get("return_source_type") == "void" or fn in SPECIAL_RETURNING_HELPERS:
            continue
        items = region_by_name.get(fn)
        if items is None:
            entry = wrappers.get(fn)
            if entry:
                items = function_region(blocks, idx_map, entry, wrapper_labels)
        if items is not None:
            wrapper_return_kinds[fn] = infer_wrapper_return_kind(
                fn, sig, items, wrapper_param_specs.get(fn, []), epilogue_labels)

    # Fresh context: probe diagnostics/declarations are intentionally discarded.
    ctx = Ctx(names, wrappers, loc_to_wrapper, blocks, idx_map, epilogue_labels,
              wrapper_sigs=wrapper_sigs, wrapper_param_specs=wrapper_param_specs,
              wrapper_return_kinds=wrapper_return_kinds, mission_id=mission_id)
    seed_global_initializer_kinds(ctx, global_initializers)

    # ---- transpile bodies ----
    generated = {}
    for fn, items in regions:
        generated[fn] = transpile_body(
            ctx, fn, items, events_by_owner, lambda e: event_name(e),
            function_params=wrapper_param_specs.get(fn, []),
            return_kind=wrapper_return_kinds.get(fn))

    # Plain (unrecognized) functions that were actually called
    while ctx.pending_plain_funcs:
        fn = ctx.pending_plain_funcs.pop(0)
        entry = wrappers.get(fn)
        if not entry or fn in generated:
            continue
        items = function_region(blocks, idx_map, entry, wrapper_labels)
        generated[fn] = transpile_body(
            ctx, fn, items, {}, lambda e: "",
            function_params=wrapper_param_specs.get(fn, []),
            return_kind=wrapper_return_kinds.get(fn))

    # Resolve the narrow integer-flag class before top-level declarations are
    # rendered, so source constructor values such as ``= 0`` survive exactly.
    promote_integer_initializer_flags(ctx, generated, global_initializers)

    # ---- assemble output ----
    out = []
    out.append("// Generated by convert_asm_to_angelscript.py (native EDF6 thread model)")
    out.append(f"// Source ASM: {os.path.basename(asm_path)}")
    out.append('#include "app:/Mission/AsCommon.h"')
    out.append("")
    out.append("Talkers g_soldiers;")
    out.append("")
    out.append("class __EventData {")
    out.append("    uint m_counter  = 0;")
    out.append("    bool m_is_break = false;")
    out.append("    bool m_is_pass = false;")
    out.append("    internal_SyncCounter m_game_thread_sync;")
    out.append("    internal_SyncCounter m_voice_thread_sync;")
    out.append("    Mutex m_mutex;")
    out.append("};")
    out.append("")
    out.append("__EventData __0000_data;")
    for event_id in range(1, max_event_id + 1):
        out.append(f"__EventData __{event_id:04X}_data;")
    out.append("")
    out.append("const uint __END_SYNC = 0x7fffffff;")
    out.append("")

    if ctx.used_flags:
        out.append("enum Flag {")
        for f in ctx.used_flags:
            m = re.fullmatch(r"FLAG_(-?\d+)", f)
            if m:
                out.append(f"    {f} = {m.group(1)},")
            else:
                out.append(f"    {f},")
        out.append("};")
        out.append("")

    for counter in sorted(ctx.counters):
        out.append(f"int {counter} = 0;")
    if ctx.counters:
        out.append("")
    # Declare read-only ASM globals using consumer-derived type evidence.
    # EDF5 absolute slots can contain either object handles or scalar IDs;
    # default to Object only when no stronger use-site contract was observed.
    read_only_type_names = {
        "int": "int",
        "float": "float",
        "bool": "bool",
        "str": "string",
        "object_group": "ObjectGroup",
        "ui": "UI",
        "talkers": "Talkers",
        "obj": "Object",
    }
    for gname in ctx.names.values():
        if gname.endswith("___Counter"):
            continue
        if gname in ASCOMMON_GLOBALS:
            continue
        if gname in ctx.declared:
            continue
        gkind = ctx.symbol_kinds.get(gname, "obj")
        gtype = read_only_type_names.get(gkind, "Object")
        ctx.global_decls.append(f"{gtype} {gname};")
        ctx.declared.add(gname)
    for decl in ctx.global_decls:
        m_decl = re.fullmatch(r"(Object|ObjectGroup|UI|Talkers|int|float|bool|string)\s+([A-Za-z_]\w*);", decl)
        if m_decl:
            original_type, name = m_decl.groups()
            kind = ctx.symbol_kinds.get(name)
            type_names = {
                "object_group": "ObjectGroup", "ui": "UI", "talkers": "Talkers",
                "obj": "Object", "int": "int", "float": "float",
                "bool": "bool", "str": "string",
            }
            decl_type = type_names.get(kind, original_type)
            init = global_initializers.get(name)
            # Integer counters proven by VM inc, team counts and the count
            # arguments to PointAirStrike / SetEnemyGenerator. Keep constructor values.
            if name in ("air_raid_count", "cannon_count", "carrier_drop_count", "spider_count", "destroyed_barams") and decl_type == "Object" and (init is None or init.k == "int"):
                decl_type = "int"


            # Source constructor floats/strings are unambiguous type evidence.
            # Integer source values are ambiguous as raw VM storage, so they do
            # not force a type; however, once target evidence establishes a
            # scalar declaration, preserve the exact source initial value.
            if init is not None and init.k in ("float", "str"):
                decl_type = "float" if init.k == "float" else "string"
                ctx.symbol_kinds[name] = init.k
            scalar_type = decl_type in ("int", "float", "bool", "string")
            if init is not None and scalar_type:
                init_text = init.t
                if decl_type == "bool":
                    init_text = to_bool_expr(init_text)
                elif decl_type == "float" and re.fullmatch(r"[-+]?\d+", init_text.strip()):
                    init_text = f"{int(init_text)}.0f"
                decl = f"{decl_type} {name} = {init_text};"
            else:
                decl = f"{decl_type} {name};"
        out.append(decl)
    out.append("")

    # ---------------- Main ----------------
    main_lines = generated.get("Main", [])
    load_plan, usercode_lines = plan_main_loading(main_lines, generated, wrappers)

    out.append("void Main()")
    out.append("{")
    out.append("    if( IsBoolState(0,::__0000_data.m_is_break,::__0000_data.m_is_break) ) return;")
    out.append("    ::__0000_data.m_counter++;")
    out.append(f"    const uint32 MAX_EVENT_ID = {max_event_id};")
    out.append("    internal_Initialize(MAX_EVENT_ID);")
    out.append('    internal_GetEventState(0).SetName("開始");')
    for event_id in range(1, max_event_id + 1):
        target = event_slots.get(event_id, "")
        tag = "終了" if target in _end_funcs else "noman"
        out.append(f'    internal_GetEventState({event_id}).SetName("{tag}");')
    out.append("    Mutex_LockObject@ __internal_thread_lock = ::__0000_data.m_mutex.Lock();")
    out.append('    internal_InitEventThread(0, ::__0000_data.m_counter, "Main", "開始");')
    out.append("")
    out.append("    BeginLoading();")
    out.extend(load_plan)
    out.append("    PreloadPlayerResource();")
    out.append("    WaitPreload();")
    out.append("    Online_WaitStart();")
    out.append("    EndLoading();")
    out.append("")
    out.append("    WaitVoice();")
    out.append("    g_soldiers = GetTalkers();")
    out.append("    ::__0000_data.m_game_thread_sync.Reset();")
    out.append("    ::__0000_data.m_voice_thread_sync.Reset();")
    out.append('    ::internal_CreateThread("__0000_voice_event");')
    out.append("    Main_usercode();")
    out.append("    ::__0000_data.m_game_thread_sync.Update(__END_SYNC);")
    out.append("    ::__0000_data.m_voice_thread_sync.Wait(__END_SYNC);")
    out.append("}")
    out.append("")

    # ---------------- Main_usercode ----------------
    out.append("void Main_usercode()")
    out.append("{")
    out.append("    if( IsBoolState(0,::__0000_data.m_is_pass,::__0000_data.m_is_pass) == false){")
    map_lines = [l for l in usercode_lines if re.match(r'^\s*Map\(', l)]
    other_lines = [l for l in usercode_lines if not re.match(r'^\s*Map\(', l)]
    for line in map_lines:
        out.append(line)
    for line in other_lines:
        out.append(line)
    out.append("    }")
    for line in event_registration_blocks(events_by_owner.get("Main", []), event_name):
        out.append(line)
    out.append("    ::__0000_data.m_game_thread_sync.Update(__END_SYNC);")
    out.append("    ::__0000_data.m_voice_thread_sync.Wait(__END_SYNC);")
    out.append("}")
    out.append("")

    out.append("void __0000_voice_event()")
    out.append("{")
    out.append("    ::__0000_data.m_voice_thread_sync.Update(__END_SYNC);")
    out.append("    ::__0000_data.m_game_thread_sync.Wait(__END_SYNC);")
    out.append("}")
    out.append("")

    # ---------------- events ----------------
    for eid in range(1, max_event_id + 1):
        ename = f"__{eid:04X}_game_event"
        ucname = f"__{eid:04X}_game_event_usercode"
        vname = f"__{eid:04X}_voice_event"
        dname = f"__{eid:04X}_data"
        target = event_slots.get(eid)
        is_end = target in _end_funcs
        is_async = event_modes_by_target.get(target) == "ASYNC"
        tag = "終了" if is_end else "noman"
        target_body = generated.get(target)
        if target_body is None:
            target_body = [f"    // WARNING: event target {target or '<missing>'} not found"]
            add_diagnostic(
                ctx, "error", "event", "<assembly>", "",
                f"event slot {eid} has no generated target {target or '<missing>'}")

        out.append(f"void {ename}()")
        out.append("{")
        out.append(f"    if( IsBoolState({eid},::{dname}.m_is_break,::{dname}.m_is_break) ) return;")
        out.append(f"    ::{dname}.m_counter++;")
        source_guard = ctx.counter_guards.get(target)
        if source_guard is None:
            out.append(f"    if( ::{dname}.m_counter != 1 ) return;")
        elif source_guard["enabled"] != 0:
            out.append(f"    if( ::{dname}.m_counter != {source_guard['threshold']} ) return;")
        # enabled==0 is explicitly repeatable in the EDF5 VM scaffold.
        if is_end:
            out.append("    if( internal_BeginFinishing() == false ) return;")
        out.append(f"    Mutex_LockObject@ __internal_thread_lock = ::{dname}.m_mutex.Lock();")
        out.append(f'    internal_InitEventThread({eid}, ::{dname}.m_counter, "{ename}", "{tag}");')
        if not is_async:
            out.append("    WaitVoice();")
            out.append("    g_soldiers = GetTalkers();")
            out.append(f"    ::{dname}.m_game_thread_sync.Reset();")
            out.append(f"    ::{dname}.m_voice_thread_sync.Reset();")
            out.append(f'    ::internal_CreateThread("{vname}");')
        out.append(f"    {ucname}();")
        if not is_async:
            out.append(f"    ::{dname}.m_game_thread_sync.Update(__END_SYNC);")
            out.append(f"    ::{dname}.m_voice_thread_sync.Wait(__END_SYNC);")
        if is_end:
            out.append("    while(true) sys_Yield();")
        out.append("}")
        out.append("")

        out.append(f"void {ucname}()")
        out.append("{")
        # Machine-readable provenance for semantic validators. Multiple event
        # slots may target the same EDF5 function, so textual call counts must
        # group these wrappers by source target rather than count each copy.
        out.append(f"    // EDF5_SOURCE_EVENT_TARGET: {target or '<missing>'}")
        out.append(f"    if( IsBoolState({eid},::{dname}.m_is_pass,::{dname}.m_is_pass) == false){{")
        out.extend(target_body)
        out.append("    }")
        for line in event_registration_blocks(events_by_owner.get(target, []), event_name):
            out.append(line)
        if not is_async:
            out.append(f"    ::{dname}.m_game_thread_sync.Update(__END_SYNC);")
            out.append(f"    ::{dname}.m_voice_thread_sync.Wait(__END_SYNC);")
        out.append("}")
        out.append("")

        if not is_async:
            out.append(f"void {vname}()")
            out.append("{")
            out.append(f"    ::{dname}.m_voice_thread_sync.Update(__END_SYNC);")
            out.append(f"    ::{dname}.m_game_thread_sync.Wait(__END_SYNC);")
            out.append("}")
            out.append("")

    if "CruiseAndRespawn" in wrappers:
        # Native M003/M008 references provide this exact return-value helper.
        # Keep it separate from event translation because its ASM wrapper uses
        # a four-argument local frame and returns the replacement carrier.
        out.append("Object CruiseAndRespawn(Object carrier_no, string position_name, string root_name, float speed)")
        out.append("{")
        out.append("    if( IsAiMoveEnd(carrier_no) == true ){")
        out.append("        DeleteObject(carrier_no);")
        out.append('        carrier_no = _InheritHashCode(carrier_no, CreateNeutral(position_name, "app:/object/e508_carrier.sgo", 1.0f));')
        out.append("        SetAiMoveSpeed(carrier_no, speed);")
        out.append("        SetAiRoute(carrier_no, root_name);")
        out.append("    }")
        out.append("    return carrier_no;")
        out.append("}")
        out.append("")

    # ---------------- leftover plain functions ----------------
    # AsCommon.h-provided helpers are never re-emitted.
    for fn, body in generated.items():
        if (fn == "Main" or fn in event_by_target or fn in NEVER_EMIT
                or fn in SPECIAL_RETURNING_HELPERS):
            continue
        sig = wrapper_sigs.get(fn)
        params = wrapper_param_specs.get(fn, [])
        param_text = ", ".join(f"{param['as_type']} {param['name']}" for param in params)
        return_kind = wrapper_return_kinds.get(fn)
        return_type = kind_to_as_type(return_kind) if return_kind else "void"
        out.append(f"{return_type} {fn}({param_text})")
        out.append("{")
        out.extend(body)
        out.append("}")
        out.append("")

    content = "\n".join(out)
    from edf6_fixups import apply_edf6_fixes
    content, fixup_counts = apply_edf6_fixes(content, mission_id=mission_id)
    output_bytes = content.encode("utf-8-sig")
    output_counts = {
        "Explicit opcode stubs": len(re.findall(r"\bUNHANDLED OPCODE\b", content)),
        "Unresolved stores": len(re.findall(r"\bUNRESOLVED\b", content)),
        "Skipped operations": len(re.findall(r"\bskipped\b", content, re.I)),
        "Control-flow fallbacks": len(re.findall(r"UNHANDLED CONTROL FLOW", content)),
    }
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    # utf-8-sig preserves the native/output convention used by this transpiler.
    # r2 evidence: BOM is a convention, not a proven loader/black-screen gate; a
    # BOM-stripped native mission was observed to load. Do not infer causality.
    with open(out_path, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write(content)

    if report_path:
        report_lines = [
            f"Source ASM: {asm_path}",
            f"Output AC: {out_path}",
            f"Source SHA-256: {hashlib.sha256(text.encode('utf-8')).hexdigest().upper()}",
            f"Output SHA-256: {hashlib.sha256(output_bytes).hexdigest().upper()}",
            "Output encoding: UTF-8 with BOM",
            "Output line endings: LF",
            f"Functions: {len(regions)}",
            f"Events: {len(events)}",
            f"Event ID mode: {event_id_mode}",
            f"Event slots: {max_event_id}",
            "Coverage counts: " + ", ".join(
                f"{key}={value}" for key, value in output_counts.items()
            ),
            f"Diagnostics: {len(ctx.diagnostics)}",
            "Diagnostic severities: " + ", ".join(
                f"{severity}={sum(1 for d in ctx.diagnostics if d.severity == severity)}"
                for severity in ("info", "warning", "error")
            ),
            "Omission kinds: " + ", ".join(
                f"{kind}={count}"
                for kind, count in sorted(ctx.omission_counts.items())
            ),
            "EDF6 fixups: " + ", ".join(
                f"{kind}={count}"
                for kind, count in sorted(fixup_counts.items())
            ),
            "Pending confirmations: " + str(sum(
                fixup_counts.get(k, 0)
                for k in ("literal_methods", "literal_speaks",
                          "SetAiSearchRadius", "AddGroupObject")
            )),
            "",
        ]
        for diagnostic in ctx.diagnostics:
            report_lines.append(
                f"{diagnostic.severity} | {diagnostic.kind} | "
                f"{diagnostic.function} | line {diagnostic.source_line} | "
                f"{diagnostic.message} | {diagnostic.source}"
            )
        report_dir = os.path.dirname(report_path)
        if report_dir:
            os.makedirs(report_dir, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("\n".join(report_lines) + "\n")

    print(f"Transpiled {asm_path} -> {out_path}")
    print(f"  functions: {len(regions)}  events: {len(events)}  "
          f"event slots: {max_event_id}  event IDs: {event_id_mode}  "
          f"end-event targets: {sorted({e.target for e in events if e.is_end})}  "
          f"diagnostics: {len(ctx.diagnostics)}")


def event_registration_blocks(owner_events, event_name):
    """Emit internal_CreateEvent blocks with CFG-aware registration/factors.

    ``EventRegistration.guard`` controls whether source RegisterEvent exists at
    all.  ``EventFactor.guard`` controls whether an already-reached
    registration receives a particular factor.  These are deliberately kept
    separate: M045 is a guarded registration, while M065 registers on every
    path and only conditionally adds its factor.

    The final internal_CreateEvent factor count is emitted as a *literal* for
    each runtime path, matching native EDF6 practice.  Guarded factor groups
    are expanded into a small decision tree; the shipping corpus currently has
    at most three distinct factor predicates for one registration.
    """
    lines = []

    def event_header(e, ename, factor_count, indent="    "):
        delay = e.delay.rstrip("fF")
        try:
            d = float(delay)
            if e.is_end and d == 100.0:
                delay_str = "100000000.00"
            else:
                delay_str = f"{d:.2f}"
        except ValueError:
            delay_str = delay
        event_type = ("EVENT_TYPE_ASYNC"
                      if source_event_is_async(e.multi) else "EVENT_TYPE_SYNC")
        return (f'{indent}internal_EventFactorRegister@ e = internal_CreateEvent("{ename}", '
                f'"{ "終了" if e.is_end else "noman" }", {delay_str}, {event_type}, '
                f'EVENT_CHECK_AND, {factor_count});')

    def emit_variant(e, ename, factors, active_guard_ids, indent):
        active = []
        for f in factors:
            # Unguarded (or registration-guard-equivalent) factors are always
            # active once this registration path has been reached.
            if not f.guard or (e.guard and f.guard == e.guard):
                active.append(f)
            elif f.guard in active_guard_ids:
                active.append(f)
        lines.append(indent + "{")
        lines.append(event_header(e, ename, len(active), indent + "    "))
        for f in active:
            lines.append(indent + "    " + f.expr + ";")
        lines.append(indent + "}")

    def emit_guard_tree(e, ename, factors, guards, idx, active, indent):
        if idx >= len(guards):
            emit_variant(e, ename, factors, active, indent)
            return
        g = guards[idx]
        lines.append(indent + f"if( {g} ){{")
        emit_guard_tree(e, ename, factors, guards, idx + 1,
                        active | {g}, indent + "    ")
        lines.append(indent + "} else {")
        emit_guard_tree(e, ename, factors, guards, idx + 1,
                        active, indent + "    ")
        lines.append(indent + "}")

    for e in owner_events:
        ename = event_name(e)
        factors = [f if isinstance(f, EventFactor) else EventFactor(str(f), "")
                   for f in e.factors]

        base_indent = "    "
        if e.guard:
            lines.append(f"    if( {e.guard} ){{")
            base_indent = "        "

        # Preserve first occurrence order of distinct factor predicates.
        guards = []
        for f in factors:
            if not f.guard or (e.guard and f.guard == e.guard):
                continue
            if f.guard not in guards:
                guards.append(f.guard)

        if guards:
            emit_guard_tree(e, ename, factors, guards, 0, set(), base_indent)
        else:
            emit_variant(e, ename, factors, set(), base_indent)

        if e.guard:
            lines.append("    }")
    return lines


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python convert_asm_to_angelscript.py <input.asm> <output.AC> [--report report.txt]")
        sys.exit(1)
    report_path = None
    if "--report" in sys.argv[3:]:
        report_index = sys.argv.index("--report")
        if report_index + 1 >= len(sys.argv):
            print("--report requires a path")
            sys.exit(1)
        report_path = sys.argv[report_index + 1]
    transpile(sys.argv[1], sys.argv[2], report_path)
