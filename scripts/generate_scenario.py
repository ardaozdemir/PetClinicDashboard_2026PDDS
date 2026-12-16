"""Generate a NEW Scenario A database. Never edit the source or overwrite an output.
Example: python scripts/generate_scenario.py data/scenario_a.db
The bundled database contains the original reference data needed to regenerate it.
"""
import argparse
import calendar
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import random
import sqlite3

if __package__:
    from .time_blocks import get_time_block
else:
    from time_blocks import get_time_block

HERE = Path(__file__).resolve().parent
# Synthetic booking probabilities by vet and month (Jan-Oct), before shift effects.
# Preventive care peaks in spring; diagnostics bookings grow over the year.
BOOKINGS = {
    1: [.68, .70, .71, .73, .72, .76, .69, .72, .75, .73],
    2: [.65, .70, .77, .82, .75, .71, .86, .82, .78, .74],
    3: [.58, .65, .81, .86, .84, .74, .68, .64, .68, .72],
    4: [.52, .55, .60, .58, .63, .66, .62, .65, .68, .64],
    5: [.66, .70, .74, .78, .82, .87, .94, .96, .97, .98],
}
# Half-hour units. Early shift 09-12 and 13-18; late shift 14-22.
EARLY = [(18, 24, .03), (26, 32, -.09), (32, 36, -.02)]
LATE = [(28, 32, -.09), (32, 38, -.03), (38, 44, .15)]
FEES = [0, 1200, 1450, 1350, 1650, 1400, 1100, 900, 1250, 1500,
        2800, 3400, 4400, 6500, 4800, 16500]


def reference_data(source, db, rng):
    for table, columns in [('Owner', 'owner_id, owner_name, phone'),
                           ('Pet', 'pet_id, pet_name, species, owner_id'),
                           ('Service', 'service_id, service_name, category'),
                           ('Veterinarian', 'vet_id, vet_name, specialty, animals')]:
        # Keep the original reference rows, including pets without an owner.
        limit = {'Owner': 400, 'Pet': 550, 'Service': 15, 'Veterinarian': 5}[table]
        rows = source.execute(f'SELECT {columns} FROM {table} ORDER BY 1 LIMIT ?', (limit,))
        db.executemany(f'INSERT INTO {table} VALUES ({",".join("?" for _ in columns.split(","))})', rows)
    # Expand the patient population to avoid 14+ visits per pet on average.
    db.executemany('INSERT INTO Owner VALUES (?,?,?)',
                   ((i, f'Owner {i:04}', str(886900000000+i)) for i in range(401, 1801)))
    for i in range(551, 2401):
        species = rng.choices(['Dog','Cat','Rabbit','Hamster','Bird'], [52,38,4,3,3])[0]
        owner = i-150 if i <= 1950 else rng.randint(1, 1800)
        db.execute('INSERT INTO Pet VALUES (?,?,?,?)', (i, f'Pet {i:04}', species, owner))


def roster(month, rng):
    # Rotate two days off over each seven-day cycle, then equalize to 20 shifts.
    n = calendar.monthrange(2026, month)[1]
    days = [date(2026, month, i) for i in range(1, n+1)]
    shifts = defaultdict(list)
    for vet, offset in enumerate([0, 1, 3, 4, 6], 1):
        work = [d for d in days if (d.weekday()-offset-month) % 7 < 5]
        for d in rng.sample(work, 20):
            shifts[d].append(vet)
    for d in days:
        if len(shifts[d]) < 2:
            donor = max(days, key=lambda x: len(shifts[x]))
            vet = next(v for v in shifts[donor] if v not in shifts[d])
            shifts[donor].remove(vet)
            shifts[d].append(vet)
    for d in days:
        vets = shifts[d]
        rng.shuffle(vets)
        # At least one early and one late clinician every day.
        early = 1 + int(len(vets) >= 4 or (len(vets) == 3 and rng.random() < .28))
        if 5 in vets and rng.random() < .50:
            vets.remove(5)
            vets.append(5)
        for i, vet in enumerate(vets):
            yield d, vet, EARLY if i < early else LATE


def services(vet, evening, month, remaining, rng):
    # One primary service per visit. Short follow-ups are common after work.
    if vet == 5:
        diagnostic = rng.random() < .60 + .021*month + .09*evening
        primary = rng.choice([10, 11, 12]) if diagnostic else rng.randint(1, 5)
    elif vet == 2:
        primary = rng.choices([13,14,15], [38,38,24])[0]
    elif vet == 3:
        primary = rng.randint(6, 9)
    elif vet == 4:
        primary = rng.choice([1,3,9,9,13,14])
    else:
        primary = rng.randint(1, 5)
    units = 3 if primary == 15 else 2
    if primary <= 9:
        units = 1 if rng.random() < (.89 if evening else .57) else 2
    if remaining == 1:
        if primary >= 10:
            primary = {2:14, 4:9, 5:10}[vet]
        units = 1
    elif units > remaining:
        primary, units = 13, 2
    ids = [primary]
    if 10 <= primary <= 12 and units == 2 and rng.random() < .62:
        ids.append(rng.choice([i for i in (10,11,12) if i != primary]))
    elif units >= 2 and primary != 15 and rng.random() < .25:
        ids.append(9 if primary < 6 else 1)
    return units, ids


def timestamp(d, slot):
    return f'{d} {slot//2:02}:{slot%2*30:02}:00'


def generate(db, rng):
    pools = defaultdict(list)
    for pet, species in db.execute('SELECT pet_id, species FROM Pet ORDER BY pet_id'):
        pools['common' if species in ('Cat','Dog') else 'exotic'].append(pet)
    last_visit = {}
    appointments, vacancies = [], []
    for month in range(1, 11):
        for day, vet, shift in roster(month, rng):
            for start, stop, effect in shift:
                p = BOOKINGS[vet][month-1] + effect + (.035 if day.weekday() >= 5 else -.014)
                count = sum(rng.random() < min(.975, p) for _ in range(stop-start))
                # Position unused half-hours before or after the booked visits.
                first = rng.randint(start, stop-count)
                vacancies.extend((day, vet, t, []) for t in range(start, stop)
                                 if not first <= t < first+count)
                slot = first
                while count:
                    units, ids = services(vet, start == 38, month, count, rng)
                    appointments.append((day, vet, slot, ids, units))
                    count -= units
                    slot += units
    # Cancellations have no service records and do not displace completed visits.
    canceled = rng.sample(vacancies, round(len(appointments)*.13/.87))
    appointments.extend((*row, 1) for row in canceled)
    for app_id, (day, vet, slot, ids, units) in enumerate(sorted(appointments), 1):
        pool = pools['exotic' if vet == 4 and rng.random() < .62 else 'common']
        eligible = day - timedelta(days=7)
        pet = rng.choice(pool)
        for _ in range(100):
            if last_visit.get(pet, date.min) <= eligible:
                break
            pet = rng.choice(pool)
        else:
            raise ValueError('No eligible patient found for this visit')
        last_visit[pet] = day
        db.execute('INSERT INTO Appointment VALUES (?,?,?,?,?,?)',
                   (app_id, timestamp(day,slot), timestamp(day,slot+units),
                    'Completed' if ids else 'Canceled', pet, vet))
        for service in ids:
            fee = round(FEES[service]*rng.uniform(.9,1.1))
            db.execute('INSERT INTO AppointmentService VALUES (?,?,?)', (app_id, service, fee))


def validate(db):
    for (start,) in db.execute('SELECT start_time FROM Appointment'):
        get_time_block(datetime.fromisoformat(start))
    checks = {
        'invalid slot': """SELECT 1 FROM Appointment WHERE strftime('%M',start_time) NOT IN ('00','30')
            OR time(end_time) > '22:00:00' OR (time(start_time) < '12:00:00' AND time(end_time) > '12:00:00')""",
        'service/status': """SELECT 1 FROM Appointment a WHERE (status='Completed') !=
            EXISTS (SELECT 1 FROM AppointmentService s WHERE a.app_id=s.app_id)""",
        'overlap': """SELECT 1 FROM (SELECT start_time,
            lag(end_time) OVER (PARTITION BY vet_id ORDER BY start_time) prev_vet,
            lag(end_time) OVER (PARTITION BY pet_id ORDER BY start_time) prev_pet
            FROM Appointment) WHERE start_time<prev_vet OR start_time<prev_pet""",
        'daily hours': '''SELECT 1 FROM Appointment GROUP BY vet_id, date(start_time)
            HAVING sum(strftime('%s',end_time)-strftime('%s',start_time)) > 8*3600''',
        'monthly shift count': '''SELECT 1 FROM Appointment GROUP BY vet_id, substr(start_time,1,7)
            HAVING count(DISTINCT date(start_time)) > 20''',
        'foreign keys': 'PRAGMA foreign_key_check',
    }
    for name, sql in checks.items():
        if db.execute(sql).fetchone():
            raise ValueError(name)
    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
        raise ValueError('SQLite integrity')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--source', type=Path, default=HERE.parent/'data'/'pet_clinic.db')
    args = parser.parse_args()
    rng = random.Random(20261216)
    with closing(sqlite3.connect(args.source.resolve().as_uri()+'?mode=ro', uri=True)) as src:
        args.output.touch(exist_ok=False)
        with closing(sqlite3.connect(args.output)) as db, db:
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript((HERE/'create_tables.sql').read_text())
            reference_data(src, db, rng)
            generate(db, rng)
            validate(db)
            print(db.execute('SELECT status, count(*) FROM Appointment GROUP BY status').fetchall())


if __name__ == '__main__':
    main()
