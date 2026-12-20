# -*- coding: utf-8 -*-
"""Post-processing pass for convert_asm_to_angelscript.py output.

Applies EDF6-compatibility fixes that the transpiler's first pass does not
handle:

1. Run-once counter guards: the transpiler emits
       Func_N___Counter = Func_N___Counter + 1;
       if( (true && (Func_N___Counter != 1)) ){ }
   with an EMPTY body - a no-op that lets duplicated event twins double-fire.
   Restored to the EDF5 semantics: wrap the following body in
   `if( Func_N___Counter == 1 ){ ... }`.
2. Carrier-cleanup loops: the transpiler hoists `ObjectNotOnRoute(X)` out of a
   condition and replaces it with `false`, leaving `(false && (X >= 0))`
   (Object vs int = compile error). Restored to
   `if( (X.IsValidity() == true) && (IsAiMoveEnd(X) == true) ){ ... }`.
3. EDF5 -> EDF6 function renames:
       SetAiAttack(x, b)          -> x.Vehicle_SetAiAttack(b)
       SetAiTacticsMode(x, b)     -> x.Vehicle_SetAiTacticsMode(b)
       Factor_VehicleRide(x)      -> Factor_RideVehicle(x)
       ObjectNotOnRoute(x)        -> IsAiMoveEnd(x)
       CreateTransporter2(...)    -> CreateTransporter(...)
       AddGroupObject(n);         -> removed / AddGroupObjectEnd();
       SetAiSearchRadius(x, d);   -> EDF41_SetAiSearchRadius(x, d) (native bundle-scoped 3450 helper)
4. Literal-object method calls (`1.Delete();`, `0.AppealAnimation(...);`) are
   commented out - EDF6 has no int-literal objects.
5. EventLightTool_AddSpotLightGroup needs the light-group name as its first
   argument in EDF6 (EDF5: 4 args, EDF6: 5 args).
6. Null-check style: `if( (X != 0) )` on a declared Object -> IsValidity().
7. Flag variables mistakenly declared `Object` (only ever assigned int
   literals, no method calls) -> `int`.
"""

import re

_FUNC_COUNTER_GUARD = re.compile(
    r'if\( \(true && \((Func_\d+___Counter) != 1\)\) \)\{')

_CARRIER_LOOP = re.compile(
    r'IsAiMoveEnd\((\w+)\);\s*\n\s*if\( \(false && \(\1\s*(?:>=|!=)\s*0\)\) \)\{')

_RE_SET_AI_ATTACK = re.compile(r'\bSetAiAttack\((\w+),\s*([^;]+?)\)')
_RE_SET_AI_TACTICS = re.compile(r'\bSetAiTacticsMode\((\w+),\s*([^;]+?)\)')
_RE_FACTOR_RIDE = re.compile(r'\bFactor_VehicleRide\(')
_RE_NOT_ON_ROUTE = re.compile(r'\bObjectNotOnRoute\(')
_RE_ADD_GROUP_OBJ = re.compile(r'^(\s*)AddGroupObject\(\s*\d+\s*\);\s*$', re.M)
_RE_SEARCH_RADIUS = re.compile(r'^(\s*)SetAiSearchRadius\(([^;]*)\);[ \t]*$', re.M)

_RE_FIX_AI_DIRECTION = re.compile(r'\bFixAiDirection\((\w+),\s*([^;]+?)\)')
_RE_ONLINE_BOOL_L = re.compile(r'\bIsOnlineMode\(\)\s*(==|!=)\s*([01])\b')
_RE_ONLINE_BOOL_R = re.compile(r'\b([01])\s*(==|!=)\s*IsOnlineMode\(\)')

_PENDING = ' // Pending Confirmation: %s (see ASM; EDF6 lacks this form)'
_RE_LITERAL_METHOD = re.compile(
    r'^(\s*)(\d+\.(?:Delete|AppealAnimation)\([^;]*\);)\s*$', re.M)
_RE_SPOTLIGHT = re.compile(
    r'EventLightTool_AddSpotLightGroup\("([^"]+)", (\d+), ([^,]+), ([^)]+)\);')
_RE_OBJ_DECL = re.compile(r'^(\s*)Object (\w+);\s*$', re.M)
_RE_INT_LIT = re.compile(r'^\s*-?\d+\s*$')
_RE_FLOAT_LIT = re.compile(
    r'^\s*[-+]?(?:(?:\d+\.\d*|\.\d+)(?:[eE][-+]?\d+)?|\d+(?:[eE][-+]?\d+))f?\s*$'
    r'|^\s*[-+]?\d+f\s*$', re.I)
_RE_NUMERIC_LIT = re.compile(
    r'^\s*[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?f?\s*$', re.I)
_RE_NULLCHECK = re.compile(r'\bif\( \((\w+) != 0\) \)\{')
_RE_ANIM_GROUP = re.compile(r'EventLightTool_AddLightGroupAnimation\("([^"]+)"')
_RE_LITERAL_SPEAK = re.compile(r'^(\s*)(Speak_Single\(\s*-?\d+, [^;]*\));\s*$', re.M)
_RE_SERGENT_GROUP = re.compile(
    r'CreateFriendGroup\((\w+),\s*([^,]+),\s*"([^"]+)",\s*(\d+),\s*([^,]+),\s*([^)]+)\);')
_RE_CRUISE_DELETE = re.compile(
    r'^(\s*)int (\w+) = 0;\s*\n\s*\2 = 0;\s*\n\s*'
    r'if\( \(\(IsAiMoveEnd\(\2\) == 1\) && \(\2 >= 0\)\) == false \) return;\s*\n\s*'
    r'\2\.Delete\(\);\s*\n\s*\2 = -1;', re.M)


def _wrap_counter_guards(text):
    n = 0
    out = []
    pos = 0
    for m in _FUNC_COUNTER_GUARD.finditer(text):
        i = m.start()
        if i < pos:
            continue
        k = m.end()
        depth = 1
        while depth > 0 and k < len(text):
            c = text[k]
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
            k += 1
        d2 = 0
        k2 = k
        while k2 < len(text):
            c = text[k2]
            if c == '{':
                d2 += 1
            elif c == '}':
                if d2 == 0:
                    break
                d2 -= 1
            k2 += 1
        counter = m.group(1)
        out.append(text[pos:i])
        out.append('if( %s == 1 ){' % counter)
        out.append(text[i:k2])
        out.append('}')
        pos = k2
        n += 1
    out.append(text[pos:])
    return ''.join(out), n


def _restore_carrier_loops(text):
    def repl(m):
        v = m.group(1)
        return 'if( (%s.IsValidity() == true) && (IsAiMoveEnd(%s) == true) ){' % (v, v)
    t2, n = _CARRIER_LOOP.subn(repl, text)
    return t2, n


def _apply_renames(text):
    counts = {}
    t, counts['SetAiAttack'] = _RE_SET_AI_ATTACK.subn(
        lambda m: '%s.Vehicle_SetAiAttack(%s)' % (m.group(1), m.group(2)), text)
    t, counts['SetAiTacticsMode'] = _RE_SET_AI_TACTICS.subn(
        lambda m: '%s.Vehicle_SetAiTacticsMode(%s)' % (m.group(1), m.group(2)), t)
    t, counts['Factor_VehicleRide'] = _RE_FACTOR_RIDE.subn(
        'Factor_RideVehicle(', t)
    t, counts['ObjectNotOnRoute'] = _RE_NOT_ON_ROUTE.subn('IsAiMoveEnd(', t)
    counts['CreateTransporter2'] = 0
    t, counts['FixAiDirection'] = _RE_FIX_AI_DIRECTION.subn(
        lambda m: f"{m.group(1)}.FixAiDirection({m.group(2)})", t)
    counts['ActionCapture'] = 0  # lowered directly from source opcode 3201

    def _online_l(m):
        op, lit = m.group(1), m.group(2)
        val = 'true' if lit == '1' else 'false'
        return f"IsOnlineMode() {op} {val}"
    def _online_r(m):
        lit, op = m.group(1), m.group(2)
        val = 'true' if lit == '1' else 'false'
        return f"{val} {op} IsOnlineMode()"
    t, n1 = _RE_ONLINE_BOOL_L.subn(_online_l, t)
    t, n2 = _RE_ONLINE_BOOL_R.subn(_online_r, t)
    counts['IsOnlineMode_bool_compare'] = n1 + n2

    # AddGroupObject(N): EDF6 has Begin/End only.
    lines = t.splitlines(keepends=True)
    out = []
    n_add = 0
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = _RE_ADD_GROUP_OBJ.match(ln)
        if m:
            j = i + 1
            while j < len(lines) and (not lines[j].strip()
                                      or lines[j].lstrip().startswith('//')):
                j += 1
            if j < len(lines) and 'AddGroupObjectEnd' in lines[j]:
                # redundant with the following AddGroupObjectEnd(); keep as a
                # marked comment so nothing is silently dropped.
                out.append(m.group(1) + '// AddGroupObject(' + 
                           re.search(r'\(\s*(\d+)\s*\)', ln).group(1) + ');' +
                           _PENDING % 'EDF5 group-selector call, redundant with AddGroupObjectEnd()')
                out.append('\n')
                n_add += 1
            else:
                out.append(m.group(1) + 'AddGroupObjectEnd();\n')
                n_add += 1
            i += 1
            continue
        out.append(ln)
        i += 1
    t = ''.join(out)
    counts['AddGroupObject'] = n_add

    t, counts['SetAiSearchRadius'] = _RE_SEARCH_RADIUS.subn(
        lambda m: m.group(1) + 'EDF41_SetAiSearchRadius(' + m.group(2) +
                  '); /* EDF5_CUSCALL:0:3450 */', t)
    return t, counts


def _comment_literal_methods(text):
    def repl(m):
        return m.group(1) + '// ' + m.group(2) + \
            _PENDING % 'literal int object ref has no EDF6 Object methods'
    return _RE_LITERAL_METHOD.subn(repl, text)


def _fix_spotlights(text):
    lines = text.splitlines(keepends=True)
    out = []
    n = 0
    for i, ln in enumerate(lines):
        m = _RE_SPOTLIGHT.search(ln)
        if not m:
            out.append(ln)
            continue
        group = None
        for j in range(i + 1, min(i + 4, len(lines))):
            gm = _RE_ANIM_GROUP.search(lines[j])
            if gm:
                group = gm.group(1)
                break
        if group is None:
            group = '\u56de\u8ee2\u706f'  # 回転灯
        tex, idx, a, b = m.groups()
        out.append('EventLightTool_AddSpotLightGroup("%s", "%s", %s, %s, %s);\n'
                   % (group, tex, idx, a, b))
        n += 1
    return ''.join(out), n


def _split_funcs(text):
    out = []
    pat = re.compile(
        r'\b(?:void|Object|ObjectGroup|int|float|bool|string|uint|uint32)\s+'
        r'([A-Za-z_]\w*)\s*\(')
    n = len(text)
    for m in pat.finditer(text):
        j = m.end()
        k = text.find('{', j)
        if k < 0 or k - j > 200:
            continue
        d = 1
        kk = k + 1
        while d > 0 and kk < n:
            c = text[kk]
            if c == '{':
                d += 1
            elif c == '}':
                d -= 1
            kk += 1
        out.append((m.group(1), k, kk))
    return out


def _flip_flag_objects(text):
    """Resolve scalar-looking `Object` globals from their literal assignments.

    - integer-only literals -> `int` (legacy flag/counter behavior);
    - numeric literals with at least one decimal/`f`/exponent form -> `float`;
    - anything else stays `Object`.

    This preserves EDF5 difficulty multipliers such as 0.8f/0.9f, including
    mixed branches like `1` vs `0.8f`, while still converting true integer
    flag slots.
    """
    # The same source identifier may name a global Object handle and an
    # unrelated scalar local in another mission function. The old whole-file
    # assignment search treated `int ally = 0;` inside a function as an
    # assignment to the global Object ally and rewrote that global to int.
    # Resolve the declaration's scope before classifying literal writes.
    funcs = _split_funcs(text)
    scopes = []
    for _, start, end in funcs:
        body = text[start:end]
        local_names = set(re.findall(
            r'\b(?:ObjectGroup|Object|int|float|bool|uint|uint32|string|UI)\s+'
            r'([A-Za-z_]\w*)\s*(?=[;=,])', body))
        scopes.append((start, end, local_names))

    def assignment_regions(declaration_pos, name):
        for start, end, _ in scopes:
            if start < declaration_pos < end:
                # Function-local variable: unrelated same-named writes in
                # other functions are not evidence of its scalar type.
                return [text[start:end]]
        # Global variable: exclude function bodies where a local declaration
        # shadows the name, including its initializer and its method calls.
        regions = []
        prev = 0
        for start, end, locals_ in scopes:
            regions.append(text[prev:start])
            if name not in locals_:
                regions.append(text[start:end])
            prev = end
        regions.append(text[prev:])
        return regions

    flips = []
    for m in _RE_OBJ_DECL.finditer(text):
        name = m.group(2)
        regions = assignment_regions(m.start(), name)
        if any(re.search(r'\b' + re.escape(name) + r'\.\w+\(', region)
               for region in regions):
            continue
        assigns = [a.strip() for region in regions for a in re.findall(
            r'\b' + re.escape(name) + r'\s*=(?!=)([^;]*);', region)]
        if not assigns:
            continue
        target = None
        if all(_RE_INT_LIT.fullmatch(a) for a in assigns):
            target = 'int'
        elif all(_RE_NUMERIC_LIT.fullmatch(a) for a in assigns) and any(
                _RE_FLOAT_LIT.fullmatch(a) for a in assigns):
            target = 'float'
        if target:
            flips.append((m.start(), m.end(), m.group(1), name, target))
    for start, end, indent, name, target in reversed(flips):
        text = text[:start] + indent + target + ' ' + name + ';' + text[end:]
    return text, len(flips)


def _comment_literal_speaks(text):
    """Speak_Single(N, ...) with an int-literal object -> marked comment (the
    EDF5 object refs can't be resolved generically; restore per mission)."""
    def repl(m):
        return m.group(1) + '// ' + m.group(2) + \
            _PENDING % 'literal int object ref (EDF5 runtime ID); map to real object per mission'
    return _RE_LITERAL_SPEAK.subn(repl, text)


def _fix_sergent_groups(text):
    """CreateFriendGroup(g_sergent, ...) -> EDF6-style individual followers
    (CreateFriend + SetAiFollow), the pattern used by working EDF6 missions."""
    def repl(m):
        var, dist, sgos, count, scale, active = m.groups()
        parts = [s for s in sgos.split(';') if s]
        if var != 'g_sergent' or len(parts) != int(count):
            return m.group(0)  # leave for manual handling
        lines = []
        for i, sgo in enumerate(parts):
            name = '\u5175\u58eb%02d' % (i + 1)  # 兵士01...
            lines.append('    %s_follower%d = CreateFriend("%s", "%s", %s, false);'
                         % (var, i + 1, name, sgo, scale))
        for i in range(len(parts)):
            lines.append('    SetAiFollow(%s, %s_follower%d);' % (var, var, i + 1))
        return '\n'.join(lines)
    return _RE_SERGENT_GROUP.subn(repl, text)


def _fix_cruise_delete(text):
    """EDF5 'wait until off-route then delete' helper: int decl + Object
    comparisons -> Object decl + IsValidity()."""
    def repl(m):
        indent, var = m.group(1), m.group(2)
        return ('%sObject %s;\n'
                '%s    %s = 0;\n'
                '%s    if( ((IsAiMoveEnd(%s) == true) && (%s.IsValidity() == true)) == false ) return;\n'
                '%s    %s.Delete();\n'
                '%s    %s = -1;' % (indent, var, indent, var, indent, var, var,
                                    indent, var, indent, var))
    return _RE_CRUISE_DELETE.subn(repl, text)


def _fix_object_nullchecks(text):
    text = _flip_flag_objects(text)[0]
    changed = 0
    funcs = _split_funcs(text)
    # global (top-level) declarations
    first_func = funcs[0][1] if funcs else len(text)
    top = text[:first_func]
    globals_obj = set(re.findall(r'\bObject\s+(\w+)\s*;', top))
    globals_int = set(re.findall(r'\bint\s+(\w+)\s*;', top))
    globals_obj -= globals_int
    # _split_funcs records offsets in the original string. Replacing a check
    # grows its text, so walking functions from the front makes later (s, e)
    # stale and can leave their final checks as Object-vs-int comparisons.
    # Apply functions right-to-left; the existing reversed(hits) keeps offsets
    # inside each function stable for the same reason.
    for name, s, e in reversed(funcs):
        body = text[s:e]
        objs = set(re.findall(r'\bObject\s+(\w+)\s*;', body))
        # A local scalar initialized on the declaration shadows a global
        # Object just as an uninitialized scalar does. Formerly `int x = 0;`
        # was invisible here and the local `if( (x != 0) )` became an invalid
        # x.IsValidity() call solely because a global Object x also existed.
        scalars = set(re.findall(
            r'\b(?:int|float|bool|uint|uint32|string)\s+(\w+)\s*(?:=[^;]*)?;', body))
        objs = (objs - scalars) | (globals_obj - scalars)
        if not objs:
            continue
        hits = [(om.start(), om.end(), om.group(1)) for om in _RE_NULLCHECK.finditer(body)]
        for start, end, v in reversed(hits):
            if v in objs:
                new = 'if( (%s.IsValidity() == true) ){' % v
                text = text[:s + start] + new + text[s + end:]
                changed += 1
    return text, changed



def _fix_base502_support_object(text):
    """Restore the inert Base502 Barga-base support object required by EDF6.

    Runtime-qualified on M003/M004/M072_1/M072_3. The EDF5 map references the
    visual/collision base implicitly; EDF6 requires ev605_bargabase.sgo to be
    loaded and instantiated. Apply by map identity rather than mission name.
    """
    if 'PreloadMap("app:/Map/ig_Base502.mac"' not in text:
        return text, 0
    changed = 0
    if 'Preload("app:/object/ev605_bargabase.sgo", -1);' not in text:
        text, n = re.subn(
            r'(PreloadMap\("app:/Map/ig_Base502\.mac",\s*"[^"]+",\s*-1\);)',
            r'\1\n    Preload("app:/object/ev605_bargabase.sgo", -1);',
            text, count=1)
        changed += n
    if 'CreateNeutral("Mapバルガ", "app:/object/ev605_bargabase.sgo", 1)' not in text:
        text, n = re.subn(
            r'(\n\s*CreatePlayer\("プレイヤー"\);[^\n]*\n)',
            r'\1    Object baruga_base = CreateNeutral("Mapバルガ", "app:/object/ev605_bargabase.sgo", 1);\n',
            text, count=1)
        changed += n
    return text, changed


def _fix_frog_nonverbal_no_caption(text, mission_id=None):
    """Suppress the technical caption path for FR_AE065B* without losing audio.

    M020_5/M078 need exact-object reaction; split the legacy Talk_AddSingle into
    Talk_AddAppeal(object, reaction_roar) + Talk_AddVoice(cue, false).  M014/H23
    is handled separately because its production fix safely uses Talk_AddEnemies
    after AllEnemyDestroy, where the final frog is the only live enemy.
    """
    if mission_id == 'M014':
        return text, 0
    pat = re.compile(
        r'(?m)^(\s*)Talk_AddSingle\((\w+),\s*"FR_AE065B\*",\s*"reaction_roar",\s*0(?:\.0+)?f?\);[^\n]*$')
    def repl(m):
        ind, obj = m.group(1), m.group(2)
        return (f'{ind}Talk_AddAppeal({obj}, "reaction_roar"); /* EDF6_COMPAT: exact-object reaction, no caption */\n'
                f'{ind}Talk_AddVoice("FR_AE065B*", false); /* EDF6_COMPAT: native wildcard voice, caption metadata disabled */')
    return pat.subn(repl, text)


def _fix_m014_h23(text, mission_id=None):
    """Apply the promoted M014/H23 AC-side compatibility contract.

    Spatial changes (+11Z rear wall and the +5 XZ reinforcement anchor) belong
    to RMPA conversion; this function only applies the proven AC lifecycle.
    """
    if mission_id != 'M014':
        return text, 0
    changed = 0
    # Dedicated persistent blocker handle.
    if re.search(r'^Object rock11;', text, re.M) and not re.search(r'^Object rock12;', text, re.M):
        text, n = re.subn(r'(?m)^(Object rock11;)$', r'\1\nObject rock12;', text, count=1)
        changed += n
    # Create blocker during mission initialization immediately after rock11.
    if 'rock12 = CreateNeutral("岩12"' not in text:
        text, n = re.subn(
            r'(?m)^(\s*rock11 = CreateNeutral\("岩11", "app:/object/RockL\.sgo", 1\.0f\);)$',
            r'\1\n    // M014/H23: persistent approach blocker for final H1E frog.\n    rock12 = CreateNeutral("岩12", "app:/object/RockL.sgo", 1.0f);',
            text, count=1)
        changed += n
    # Final frog must route immediately, then remove blocker.
    target = 'SetAiRoute(last_frog, "カエル04ルート"); /* EDF5_CUSCALL:0:3101 */'
    if target in text and 'DeleteObject(rock12);' not in text:
        text = text.replace(target, target + '\n    DeleteObject(rock12);', 1)
        changed += 1
    # H23 dedicated reinforcement anchor paired with the RMPA compatibility point.
    old_anchor = 'CreateEnemyGroup("カエル04", 1.0f,'
    if old_anchor in text:
        text = text.replace(old_anchor, 'CreateEnemyGroup("カエル04増援", 1.0f,')
        changed += 1
    # Production no-caption roar. This event runs after AllEnemyDestroy; only
    # the final frog may be live, so the native Talk_AddEnemies path is safe.
    pat = re.compile(
        r'(?m)^(\s*)TalkBegin\(\);[^\n]*\n'
        r'\1Talk_AddSingle\(last_frog, "FR_AE065B\*", "reaction_roar", 0(?:\.0+)?f?\);[^\n]*\n'
        r'\1TalkEnd\(\);[^\n]*$')
    def roar(m):
        ind=m.group(1)
        return (f'{ind}if( last_frog.IsAlive() ){{\n'
                f'{ind}    TalkBegin(); /* EDF5_CUSCALL:0:4100 */\n'
                f'{ind}    Talk_AddEnemies(1, "FR_AE065B*", "reaction_roar", 0.0f, 0.0f);\n'
                f'{ind}    TalkEnd(); /* EDF5_CUSCALL:0:4101 */\n'
                f'{ind}}}')
    text, n = pat.subn(roar, text, count=1)
    changed += n
    return text, changed



def apply_edf6_fixes(text, mission_id=None):
    """Run the whole fixup pass. Returns (fixed_text, counts_dict)."""
    counts = {}
    text, counts['counter_guards'] = _wrap_counter_guards(text)
    text, rn = _apply_renames(text)
    counts.update(rn)
    text, counts['carrier_loops'] = _restore_carrier_loops(text)
    text, counts['literal_methods'] = _comment_literal_methods(text)
    text, counts['literal_speaks'] = _comment_literal_speaks(text)
    # 1013 follower-group semantics are lowered in mission_ac_engine; the old
    # regex expansion duplicated the same followers after 3400 had already
    # recovered their handles. Keep the legacy helper for provenance only.
    counts['sergent_groups'] = 0
    text, counts['cruise_delete'] = _fix_cruise_delete(text)
    text, counts['spotlights'] = _fix_spotlights(text)
    text, counts['flag_flips'] = _flip_flag_objects(text)
    text, counts['nullchecks'] = _fix_object_nullchecks(text)
    text, counts['base502_support'] = _fix_base502_support_object(text)
    text, counts['m014_h23'] = _fix_m014_h23(text, mission_id=mission_id)
    text, counts['frog_no_caption'] = _fix_frog_nonverbal_no_caption(text, mission_id=mission_id)
    counts['conditional_event_factor_mission_fixups'] = 0  # generic CFG-aware lowering lives in mission_ac_engine
    return text, counts
