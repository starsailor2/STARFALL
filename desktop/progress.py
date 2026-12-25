"""Compact desktop checklist shared by both renderers."""


def checklist(plan):
    steps = plan['steps']
    current = plan['index']
    first = max(0, min(current - 1, len(steps) - 4))
    rows = []
    if first:
        rows.append(('more', f'{first} earlier'))
    for index in range(first, min(len(steps), first + 4)):
        if index == current:
            status = 'current'
        elif index > current:
            status = 'pending'
        else:
            status = 'uncertain' if index in plan.get('unverified', ()) else 'done'
        text = ' '.join(steps[index].split()).strip().rstrip('.')
        rows.append((status, text[:299] + '…' if len(text) > 300 else text))
    remaining = len(steps) - first - 4
    if remaining > 0:
        rows.append(('more', f'{remaining} more'))
    return rows


def plain_checklist(rows):
    icons = {'current': '➜', 'pending': '·', 'done': '✓', 'uncertain': '○', 'more': '…'}
    lines = []
    for state, text in rows:
        limit = 64 if state == 'current' else 32
        label = text if len(text) <= limit else text[:limit - 1] + '…'
        lines.append(f'{icons[state]}   {label}')
    return '\n'.join(lines)
