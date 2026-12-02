"""Every AI status code -> one plain sentence (Amendment B §1.9b). A test checks every code has a template."""

T = {
    'script_best': 'Your script is the best known for this job.',
    'rec_ready': 'Best known for this job: {profile}. {gain} against your script, {status}.',
    'potential': 'The model suggests about {w} W could hold. A learning session can test it.',
    'wait_steady': 'Switching when this job has been steady for {n} min ({left} to go).',
    'wait_dwell': 'Holding: {n} min between changes ({left} left).',
    'not_validated': 'Not switching: this profile is not validated yet.',
    'not_confident': 'Not switching: forecast error is {s} °C.',
    'lockout': 'Not switching for {left}: {reason}.',
    'release_wait': 'Back to your script after {n} quiet minutes ({left} left).',
    'fallback': 'Back to your script: {reason}.',
    'idle': 'Nothing to do at idle: your script is in charge.',
    'active': 'Running the profile for this job.',
    'not_material': 'Staying on the current profile: the better one differs too little to switch.',
    'recently_left': 'Not switching back yet: that profile was left {left} ago (30 min rule).',
    'hourly_limit': 'Holding: already 4 changes this hour.',
    'not_healthy': 'Not switching: sensors are not healthy.',
    'lim_thermal': 'At {w} W the CPU would settle at {t} °C; the target is {tgt} °C.',
    'lim_vrm': 'The VRM plate would reach {t} °C (limit {lim}).',
    'lim_vrhot': 'VR-HOT happened at {w} W on {date}.',
    'lim_ec': 'The EC throttled at {w} W at {b} % battery on {date}.',
    'lim_charger': 'Above {w} W the charger cannot keep up and the battery drains.',
    'lim_tdc': 'The CPU is limited by VRM current at about {w} W; more watts would not be used.',
    'lim_knee': 'Beyond {w} W, 1 % more power gives less than {g} % more work.',
    'lim_proven': '{w} W is the highest power proven on this cooling so far.',
    'below_floor_event': '{event} happened at {w} W, which is below your script\'s limit. The AI does not go lower.',
    'session': 'Learning: {goal}, round {i} of {n}.',
    'standby_battery': 'On battery: your script is in charge.',
    'paused': 'Paused.',
    'failsafe': 'Stopped: {reason}.',
    'contested': 'Another program keeps changing the limits; AI auto stopped.',
    'observing': 'Watching and learning. Nothing is changed.',
    'off': 'AI is off.',
}


def mmss(s):
    if s is None:
        return '–'
    s = int(max(0, s))
    return f'{s // 60}:{s % 60:02d}'


def say(code, **kw):
    t = T.get(code)
    if t is None:
        return code
    try:
        return t.format(**kw)
    except (KeyError, IndexError, ValueError):
        return t.split('{')[0].strip() or code
