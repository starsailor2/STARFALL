"""What happened in your real Starfall sessions: what it heard, how fast, how loud the room was,
which sentences it dropped as not your voice, what it decided and how long tasks took.

    .venv\\Scripts\\python.exe hearing\\live_report.py [--last N]     (default: the last session)

Reads state/session-log.jsonl (local only; turn off with "session_log": false in state/settings.json).
"""
import argparse
import json
from pathlib import Path
import statistics
import time

ROOT = Path(__file__).resolve().parents[1]


def sessions(rows):
    current = None
    for row in rows:
        if row['step'] == 'session_started':
            current = {'start': row, 'rows': []}
            yield current
        elif current is not None:
            current['rows'].append(row)
            if row['step'] == 'session_ended':current = None


def median(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.median(values), 2) if values else None


def main():
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--last', type=int, default=1)
    parser.add_argument('--log', default=str(ROOT / 'state/session-log.jsonl'))
    args = parser.parse_args()
    path = Path(args.log)
    if not path.exists():raise SystemExit('No session log yet: use Starfall, then run this again.')
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        try:rows.append(json.loads(line))
        except ValueError:pass
    found = list(sessions(rows))[-args.last:]
    if not found:raise SystemExit('No sessions in the log yet.')
    for session in found:
        start = session['start']['t']
        print(f'=== session at {time.strftime("%H:%M:%S", time.localtime(start))} '
              f'({session["start"].get("microphone")}, fast model {session["start"].get("fast")})')
        heard, tasks, ignored = [], [], []
        last_heard = None
        for row in session['rows']:
            at = f'{row["t"] - start:6.1f}s'
            if row['step'] == 'heard':
                last_heard = row; heard.append(row)
                fixed = f'   (heard as “{row["raw"]}”)' if row.get('raw') and row['raw'].rstrip('.?!') != str(row.get('text')).rstrip('.?!') else ''
                print(f'{at}  you said “{row.get("text")}”  ·  {row.get("after")} s after you stopped  ·  '
                      f'voice {row.get("voice")}  ·  SNR {row.get("snr_db")} dB{"  ·  while busy" if row.get("busy") else ""}{fixed}')
            elif row['step'] == 'ignored':
                ignored.append(row)
                print(f'{at}  dropped {row.get("seconds")} s of sound: {row.get("why")} (score {row.get("score")})')
            elif row['step'] == 'understand':
                print(f'{at}     → understood by {row.get("path")}')
            elif row['step'] == 'decided':
                print(f'{at}     → model decided: {"for you" if row.get("for_me") else "not for Starfall"}'
                      f'{", " + str(row.get("route")) if row.get("for_me") else ""}{", " + str(row.get("depth")) if row.get("depth") else ""} ({row.get("ms")} ms)')
            elif row['step'] == 'command':
                print(f'{at}        · {row.get("line")}')
            elif row['step'] == 'worker':
                print(f'{at}        ~ {row.get("message")}')
            elif row['step'] == 'approval_asked':
                print(f'{at}     → asked to allow: {row.get("summary")} ({row.get("reason")})')
            elif row['step'] == 'approval_reply':
                print(f'{at}     → your answer “{row.get("text")}” → {row.get("action")}')
            elif row['step'] == 'plan':
                print(f'{at}     → plan: ' + '  ›  '.join(f'{i}. {x}' for i, x in enumerate(row.get('steps') or [], 1)))
            elif row['step'] == 'handed_over':
                print(f'{at}     → the answer was an action, done as a task: “{row.get("text")}”')
            elif row['step'] == 'task':
                tasks.append({'start': row, 'heard': last_heard})
                waited = f'{row["t"] - last_heard["t"]:.2f} s after the words' if last_heard else ''
                part = f'step {row["plan_step"]} ' if row.get('plan_step') else ''
                print(f'{at}     → {part}task “{row.get("text")}” ({row.get("mode")}, {row.get("depth")}, {row.get("model")}) {waited}')
            elif row['step'] == 'result':
                if tasks and 'result' not in tasks[-1]:tasks[-1]['result'] = row
                took = f'{row["t"] - tasks[-1]["start"]["t"]:.1f} s' if tasks else ''
                print(f'{at}     → {row.get("status")} in {took}: {str(row.get("text"))[:90]}')
            elif row['step'] in ('hearing_error', 'session_ended'):
                print(f'{at}  {row["step"]}: {row.get("message") or row.get("reason")}')
        print('\n--- summary')
        print(f'sentences heard {len(heard)}  ·  dropped as not your voice {len(ignored)}  ·  tasks {len(tasks)}')
        print(f'words ready after you stop: median {median([h.get("after") for h in heard])} s  ·  '
              f'room SNR median {median([h.get("snr_db") for h in heard])} dB  ·  your voice score median {median([h.get("voice") for h in heard])}')
        starts = [t['start']['t'] - t['heard']['t'] for t in tasks if t.get('heard')]
        done = [t['result']['t'] - t['start']['t'] for t in tasks if t.get('result')]
        print(f'words → task started: median {median(starts)} s  ·  task → result: median {median(done)} s\n')


if __name__ == '__main__':
    main()
