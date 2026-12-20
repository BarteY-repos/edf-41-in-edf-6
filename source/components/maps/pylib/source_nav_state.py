"""Native EDF6 fence resolution and separately calibrated profile states."""


def effective_fence(category, fence):
    # EDF.dll +127B10 and +125C80, for MAPB categories 1..11.
    if fence is not None and fence != -1:
        return fence
    if category in (1, 11):
        return 2
    if category in (2, 4, 5, 6, 7, 8, 9):
        return 1
    if category in (3, 10):
        return 0
    raise ValueError(f'Unknown category {category}')


def state_pair(category, fence, has_collision):
    if not has_collision:
        return (0, 0)
    resolved = effective_fence(category, fence)
    # Preserve the calibrated scope. Native fence resolution alone does not
    # establish NAV membership for categories without reference geometry.
    if fence in (None, -1):
        if category == 2:
            return (0, 0)
        if category in (7, 9):
            raise ValueError(f'Unqualified category {category}')
    elif fence == 2:
        raise ValueError('Unqualified explicit FenceType 2')
    if resolved in (0, 1, 2, 3):
        return ((0, 0), (2, 0), (1, 1), (1, 0))[resolved]
    raise ValueError(f'Unknown FenceType {fence}')
