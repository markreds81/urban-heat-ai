#!/usr/bin/env python3
"""Read-only, reproducible audit of SIR Toscana air temperature (AIR_TEMP) in uhai.

Reads the operational model only (values already in degrees Celsius; the
importer converts the original BUFR B12101 kelvin). No interpolation or
database writes. Optionally reconciles timestamp counts with an original
MeteoHub JSONL file.
"""
from __future__ import annotations
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import math
import os
from pathlib import Path
import statistics
import subprocess

import psycopg
from psycopg.rows import dict_row

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    'DB-All.e time ranges': 'https://arpa-simc.github.io/dballe/general_ref/tranges.html',
    'DB-All.e vertical levels': 'https://arpa-simc.github.io/dballe/general_ref/ltypes.html',
    'DB-All.e JSON format': 'https://arpa-simc.github.io/dballe/general_ref/json.html',
    'WMO BUFR 012101 (unit reference; local reviewed catalog)': 'https://codes.wmo.int/bufr4/b/12/101',
}


NETWORK = 'SIR'
# Original MeteoHub records imported as AIR_TEMP / INSTANT_2M (importers/import_meteohub.py).
SOURCE_NETWORK = 'sir-toscana'
SOURCE_LEVEL = [103, 2000, None, None]
SOURCE_TIMERANGE = [254, 0, 0]


def iso(stamp):
    return datetime.fromtimestamp(stamp, UTC).isoformat().replace('+00:00', 'Z')


def timestamp(value):
    date = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if date.tzinfo is None:
        raise ValueError('start/end require an explicit UTC offset')
    if date.microsecond:
        raise ValueError('start/end must use whole seconds')
    return int(date.timestamp())


def cadence(times, start, end):
    """Infer a diagnostic modal cadence/phase, never a guaranteed schedule."""
    times = sorted(set(times))
    gaps = Counter(b - a for a, b in zip(times, times[1:]))
    if not gaps:
        return dict(
            cadence_seconds=None,
            mode_tied=False,
            modal_gap_share=None,
            phase_seconds=None,
            expected_slots=None,
            matched_slots=None,
            off_grid=None,
            missing_slots=None,
            grid_coverage_pct=None,
            max_gap_seconds=None,
            longer_gaps=0,
        )
    peak = max(gaps.values())
    modes = sorted(g for g, n in gaps.items() if n == peak)
    step = modes[0]
    phases = Counter(t % step for t in times)
    phase = min(p for p, n in phases.items() if n == max(phases.values()))
    first = start + (phase - start) % step
    expected = max(0, (end - 1 - first) // step + 1)
    matched = sum(start <= t < end and t % step == phase for t in times)
    return dict(
        cadence_seconds=step,
        mode_tied=len(modes) > 1,
        modal_gap_share=round(peak / sum(gaps.values()), 6),
        phase_seconds=phase,
        expected_slots=expected,
        matched_slots=matched,
        off_grid=len(times) - matched,
        missing_slots=expected - matched,
        grid_coverage_pct=round(100 * matched / expected, 3) if expected else None,
        max_gap_seconds=max(gaps),
        longer_gaps=sum(n for g, n in gaps.items() if g > step),
    )


def availability(series, targets, tolerance=0):
    """At most one observed value per series; never use future observations."""
    result = []
    for t in targets:
        ages = []
        for times in series:
            i = bisect_right(times, t) - 1
            if i >= 0 and t - times[i] <= tolerance:
                ages.append(t - times[i])
        result.append(
            dict(
                at=iso(t),
                stations=len(ages),
                exact=sum(a == 0 for a in ages),
                max_age_seconds=max(ages) if ages else None,
            )
        )
    return result


def write_csv(path, rows):
    if not rows:
        return
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit(start, end):
    config = dict(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv(
            'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
        ),
    )
    # One consistent snapshot; a server-side cursor streams observations in batches.
    with psycopg.connect(**config, row_factory=dict_row) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        inventory = conn.execute(
            '''SELECT v.code,v.unit,count(*) AS observations,
            count(distinct o.fk_meteo_station) AS stations,min(observed_at) AS first,max(observed_at) AS last
            FROM uhai.meteo_observation o JOIN uhai.meteo_variable v ON v.pkid=o.fk_meteo_variable
            JOIN uhai.meteo_station s ON s.pkid=o.fk_meteo_station
            JOIN uhai.meteo_network n ON n.pkid=s.fk_meteo_network
            WHERE n.code=%s GROUP BY v.code,v.unit ORDER BY v.code''',
            (NETWORK,),
        ).fetchall()
        temp = [r for r in inventory if r['code'] == 'AIR_TEMP']
        if len(temp) != 1 or temp[0]['unit'] != '°C':
            raise ValueError('Expected AIR_TEMP in °C')
        first, last = temp[0]['first'], temp[0]['last']
        start = (
            timestamp(start)
            if start
            else int(
                first.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
            )
        )
        end = (
            timestamp(end)
            if end
            else int(
                (
                    last.replace(hour=0, minute=0, second=0, microsecond=0)
                    + timedelta(days=1)
                ).timestamp()
            )
        )
        if end <= start or end - start > 366 * 86400:
            raise ValueError('Require 0 < end-start <= 366 days; split longer audits')
        stations = {
            r['pkid']: r
            for r in conn.execute(
                '''SELECT s.pkid,s.display_name,n.code AS network,s.code,s.elevation,
            ST_X(s.geom) AS lon,ST_Y(s.geom) AS lat FROM uhai.meteo_station s
            JOIN uhai.meteo_network n ON n.pkid=s.fk_meteo_network WHERE n.code=%s ORDER BY s.pkid''',
                (NETWORK,),
            )
        }
        groups = {}
        digest = hashlib.sha256()
        with conn.cursor(name='temperature_audit') as cur:
            cur.itersize = 10000
            cur.execute(
                '''SELECT o.fk_meteo_station,o.observed_at,o.value,c.code AS context,
                c.processing,c.level_type,c.level_height FROM uhai.meteo_observation o
                JOIN uhai.meteo_variable v ON v.pkid=o.fk_meteo_variable
                JOIN uhai.meteo_context c ON c.pkid=o.fk_meteo_context
                JOIN uhai.meteo_station s ON s.pkid=o.fk_meteo_station
                JOIN uhai.meteo_network n ON n.pkid=s.fk_meteo_network
                WHERE n.code=%s AND v.code='AIR_TEMP' AND o.observed_at >= %s AND o.observed_at < %s
                ORDER BY c.code,o.fk_meteo_station,o.observed_at,o.pkid''',
                (NETWORK, datetime.fromtimestamp(start, UTC), datetime.fromtimestamp(end, UTC)),
            )
            for r in cur:
                context = (r['context'], r['processing'], r['level_type'], r['level_height'])
                g = groups.setdefault(context, defaultdict(list))
                stamp = r['observed_at'].timestamp()
                if stamp != int(stamp):
                    raise ValueError(
                        'Sub-second observations require explicit precision handling'
                    )
                g[r['fk_meteo_station']].append((int(stamp), r['value']))
                digest.update(
                    (json.dumps(r, default=str, sort_keys=True) + '\n').encode()
                )
        if not groups:
            raise ValueError('No temperature observations in requested window')
    all_station_rows, all_slots, contexts, heatmaps, time_counts = [], [], [], [], []
    for i, (key, group) in enumerate(groups.items(), 1):
        cid = f'C{i}'
        station_rows = []
        values = []
        exact = Counter()
        for sid, obs in group.items():
            times = sorted({o[0] for o in obs})
            exact.update(times)
            vals = [o[1] for o in obs if math.isfinite(o[1])]
            values.extend(vals)
            row = dict(
                context=cid,
                **stations[sid],
                observations=len(obs),
                timestamps=len(times),
                duplicate_timestamps=len(obs) - len(times),
                first=iso(times[0]),
                last=iso(times[-1]),
                min_c=min(vals) if vals else None,
                max_c=max(vals) if vals else None,
                nonfinite=len(obs) - len(vals),
                **cadence(times, start, end),
            )
            station_rows.append(row)
        time_counts.extend(
            dict(context=cid, at=iso(t), stations=n) for t, n in sorted(exact.items())
        )
        station_rows.sort(
            key=lambda r: (
                r['cadence_seconds'] or math.inf,
                r['display_name'],
                r['pkid'],
            )
        )
        all_station_rows.extend(station_rows)
        grids = []
        series = [sorted({o[0] for o in obs}) for obs in group.values()]
        # UTC clock-hour grids; boundary timestamps in the chosen [start,end) window.
        for step, tolerance in [(3600, 0), (10800, 0), (3600, 900), (3600, 3600)]:
            targets = list(range(start + (-start) % step, end, step))
            rows = availability(series, targets, tolerance)
            for row in rows:
                all_slots.append(
                    dict(
                        context=cid,
                        grid_seconds=step,
                        tolerance_seconds=tolerance,
                        **row,
                    )
                )
            counts = [r['stations'] for r in rows]
            always = [
                sid
                for sid, times in zip(group, series)
                if targets
                and all(
                    row['stations'] == 1
                    for row in availability([times], targets, tolerance)
                )
            ]
            grids.append(
                dict(
                    step=step,
                    tolerance=tolerance,
                    slots=len(rows),
                    minimum=min(counts) if counts else None,
                    median=statistics.median(counts) if counts else None,
                    maximum=max(counts) if counts else None,
                    always_count=len(always),
                    always_station_ids=sorted(always),
                )
            )
        daily_targets = list(range(start, end, 86400))
        hm = []
        for row in station_rows:
            times = [o[0] for o in group[row['pkid']]]
            hm.append(
                dict(
                    pkid=row['pkid'],
                    display_name=row['display_name'],
                    counts=[
                        sum(d <= t < min(d + 86400, end) for t in times)
                        for d in daily_targets
                    ],
                )
            )
        heatmaps.append(
            dict(context=cid, days=[iso(d) for d in daily_targets], stations=hm)
        )
        contexts.append(
            dict(
                id=cid,
                context_code=key[0],
                processing=key[1],
                level_type=key[2],
                level_height=key[3],
                declared_instantaneous_2m=(key[1:] == ('instant', 'height_above_ground', 2.0)),
                observations=sum(len(o) for o in group.values()),
                stations=len(group),
                min_c=min(values) if values else None,
                max_c=max(values) if values else None,
                cadence_station_counts=dict(
                    Counter(str(r['cadence_seconds']) for r in station_rows)
                ),
                unique_observation_times=len(exact),
                max_simultaneous=max(exact.values()),
                all_station_instants=sum(n == len(group) for n in exact.values()),
                grids=grids,
            )
        )
    return dict(
        generated_at=datetime.now(UTC).isoformat(),
        window_start=iso(start),
        window_end_exclusive=iso(end),
        database=config['dbname'],
        inventory=inventory,
        station_inventory_count=len(stations),
        observation_sha256=digest.hexdigest(),
        contexts=contexts,
        stations=all_station_rows,
        slots=all_slots,
        daily=heatmaps,
        time_counts=time_counts,
        sources=SOURCES,
    )


def verify_source(path, data):
    """Reconcile raw non-null temperature counts by timestamp, not just totals.

    This does not prove that each station/value matches; it verifies temporal
    counts and the exact source-file fingerprint without modifying either input.
    """
    start, end = timestamp(data['window_start']), timestamp(
        data['window_end_exclusive']
    )
    counts = Counter()
    nulls = 0
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for line in source:
            digest.update(line)
            if not line.strip():
                continue
            record = json.loads(line)
            stamp = timestamp(record['date'])
            if not start <= stamp < end:
                continue
            if record.get('network') != SOURCE_NETWORK:
                continue
            for block in record['data']:
                # Only the mapping imported as AIR_TEMP / INSTANT_2M.
                if block.get('level') != SOURCE_LEVEL or block.get('timerange') != SOURCE_TIMERANGE:
                    continue
                entry = block.get('vars', {}).get('B12101')
                if entry is not None:
                    if entry['v'] is None:
                        nulls += 1
                    else:
                        counts[iso(stamp)] += 1
    db_counts = Counter()
    for row in data['time_counts']:
        db_counts[row['at']] += row['stations']
    mismatches = [
        dict(at=t, source=counts[t], database=db_counts[t])
        for t in sorted(counts.keys() | db_counts.keys())
        if counts[t] != db_counts[t]
    ]
    return dict(
        file=path.name,
        sha256=digest.hexdigest(),
        nonnull_temperatures=sum(counts.values()),
        null_temperatures=nulls,
        temporal_count_mismatches=mismatches,
        method='Non-null raw records versus distinct station/context timestamps in the database; no row-value equality claim',
    )


def table(headers, rows):
    esc = lambda v: html.escape(str(v))
    return (
        '<table><thead><tr>'
        + ''.join(f'<th>{esc(x)}</th>' for x in headers)
        + '</tr></thead><tbody>'
        + ''.join(
            '<tr>' + ''.join(f'<td>{esc(x)}</td>' for x in row) + '</tr>'
            for row in rows
        )
        + '</tbody></table>'
    )


def report(data):
    parts = []
    overview = []
    for c in data['contexts']:
        exact = [
            r
            for r in data['slots']
            if r['context'] == c['id']
            and r['grid_seconds'] == 3600
            and r['tolerance_seconds'] == 0
        ]
        low = sum(r['stations'] < 0.1 * c['stations'] for r in exact)
        overview.append(
            f"<li><strong>{c['id']}: {c['observations']:,} osservazioni / {c['stations']} stazioni.</strong> Mediana alle ore esatte: {c['grids'][0]['median']:g} stazioni; {low}/{len(exact)} ore con meno del 10% della rete.</li>"
        )
    parts.append(
        '<section><h2>Tre messaggi per la call</h2><ul>'
        + ''.join(overview)
        + '<li>La cadenza di acquisizione non è la durata di una media: i contesti vanno letti separatamente dalle frequenze osservate.</li><li>Prima dell’interpolazione, chiarire i vuoti comuni e concordare istanti, area e controlli di qualità. Aumentare la tolleranza non crea simultaneità.</li></ul></section>'
    )
    if data.get('source_verification'):
        v = data['source_verification']
        status = (
            'corrispondono per ogni timestamp'
            if not v['temporal_count_mismatches']
            else 'NON corrispondono: verificare summary.json'
        )
        parts.append(
            f'''<section><h2>Controllo del file MeteoHub originale</h2><p>{v['nonnull_temperatures']:,} temperature non nulle nella finestra; {v['null_temperatures']} valori nulli. I conteggi temporali del file e del database <strong>{status}</strong>.</p><p>Questo verifica i conteggi, non l’uguaglianza riga per riga dei valori. Le assenze confermate nel file non sono spiegate dal caricamento nel database: restano da chiarire esportazione, acquisizione o trasmissione della rete.</p><footer>{html.escape(v['file'])}<br>SHA-256: {v['sha256']}</footer></section>'''
        )
    for ctx in data['contexts']:
        cid = ctx['id']
        rows = [r for r in data['stations'] if r['context'] == cid]
        grids = ctx['grids']
        hourly = grids[0]
        desc = (
            'I metadati dichiarano misure istantanee a 2 m dal suolo.'
            if ctx['declared_instantaneous_2m']
            else 'Contesto da interpretare prima di qualsiasi integrazione.'
        )
        parts.append(
            f'''<section><h2>{cid} · Confrontabilità dichiarata</h2><p>{desc}
        Contesto <code>{html.escape(ctx['context_code'])}</code> ({html.escape(ctx['processing'])}, {html.escape(ctx['level_type'])}{'' if ctx['level_height'] is None else f", {ctx['level_height']:g} m"}).</p>
        <div class="cards"><div><b>{ctx['observations']:,}</b> osservazioni</div><div><b>{ctx['stations']}</b> stazioni</div>
        <div><b>{ctx['all_station_instants']}</b> istanti con tutte le stazioni</div></div>
        <p>Intervallo dei valori finiti: {ctx['min_c']:.2f}–{ctx['max_c']:.2f} °C. Estremi descrittivi, non validazione fisica né intensità UHI.</p>
        <p>Il modello operativo non conserva flag di qualità: l'importer rifiuta i file con attributi di qualità non mappati, quindi l'assenza di flag non significa misura validata.</p></section>'''
        )
        parts.append(
            '<section><h2>Frequenze osservate, non frequenze nominali</h2>'
            + table(
                ['Passo modale (min)', 'Stazioni'],
                [
                    (float(k) / 60 if k != 'None' else 'non stimabile', v)
                    for k, v in sorted(
                        ctx['cadence_station_counts'].items(),
                        key=lambda x: float(x[0]) if x[0] != 'None' else math.inf,
                    )
                ],
            )
            + '<p>Il passo è la moda delle differenze tra timestamp consecutivi per stazione e contesto. In caso di parità viene scelto il passo minore e segnalata l’ambiguità nel CSV. Non dimostra una diversa aggregazione temporale.</p></section>'
        )
        parts.append(
            '<section><h2>Quante stazioni possiamo confrontare insieme?</h2>'
            + table(
                [
                    'Griglia UTC',
                    'Tolleranza',
                    'Istanti',
                    'Min',
                    'Mediana',
                    'Max',
                    'Stazioni presenti SEMPRE',
                ],
                [
                    (
                        f"{g['step']//3600} h",
                        f"{g['tolerance']//60} min",
                        g['slots'],
                        g['minimum'],
                        g['median'],
                        g['maximum'],
                        g['always_count'],
                    )
                    for g in grids
                ],
            )
            + '<p><strong>Tolleranza zero:</strong> coincidenza esatta del timestamp. Le righe con tolleranza sono solo un confronto con la consultazione GIS: includono dati precedenti, mai futuri, e NON producono misure simultanee. Il sottoinsieme “sempre” mantiene le stesse stazioni in tutti gli istanti della griglia.</p>'
        )
        slots = [
            r
            for r in data['slots']
            if r['context'] == cid
            and r['grid_seconds'] == 3600
            and r['tolerance_seconds'] == 0
        ]
        bars = ''.join(
            f'<rect x="{45+j*700/max(1,len(slots)):.2f}" y="{190-r["stations"]*160/ctx["stations"]:.2f}" width="{max(0.5,700/max(1,len(slots))-0.3):.2f}" height="{r["stations"]*160/ctx["stations"]:.2f}" fill="#237d91"><title>{r["at"]}: {r["stations"]} stazioni</title></rect>'
            for j, r in enumerate(slots)
        )
        parts.append(
            f'<svg viewBox="0 0 780 230" role="img" aria-label="Stazioni con misura esatta a ogni ora UTC"><text x="5" y="22">{ctx["stations"]}</text><text x="20" y="193">0</text>{bars}<text x="45" y="219">{data["window_start"]}</text><text x="490" y="219">{data["window_end_exclusive"]} (escluso)</text></svg></section>'
        )
        low = [r for r in slots if r['stations'] < 0.1 * ctx['stations']]
        zero = [r['at'] for r in slots if r['stations'] == 0]
        parts.append(
            f'<section><h2>Vuoti condivisi: il limite principale del campione</h2><p><strong>{len(low)} ore su {len(slots)}</strong> hanno meno del 10% delle stazioni con una misura esatta. Ore senza alcuna temperatura: {", ".join(zero) or "nessuna"}.</p>'
        )
        parts.append(
            table(
                ['Ora UTC', 'Stazioni esatte'], [(r['at'], r['stations']) for r in low]
            )
        )
        parts.append(
            '<p>La soglia del 10% è soltanto un evidenziatore descrittivo, non una soglia di accettazione scientifica. Una griglia trioraria non risolve automaticamente questi vuoti. Prima di ridurre la rete a un sottoinsieme fisso, chiarire le assenze comuni e concordare una politica esplicita sugli istanti mancanti.</p></section>'
        )
        days = sorted({r['at'][:10] for r in slots})
        cells = ''
        for di, day in enumerate(days):
            cells += f'<text x="0" y="{45+di*30}">{day}</text>'
            for r in slots:
                if r['at'].startswith(day):
                    hour = int(r['at'][11:13])
                    n = r['stations']
                    alpha = n / ctx['stations']
                    cells += f'<rect x="{100+hour*26}" y="{28+di*30}" width="24" height="25" fill="rgb({int(235-205*alpha)},{int(242-105*alpha)},{int(245-85*alpha)})"><title>{r["at"]}: {n}</title></rect>'
        for hour in range(24):
            cells += f'<text x="{102+hour*26}" y="18">{hour:02d}</text>'
        parts.append(
            f'<section><h2>Disponibilità alle ore esatte, giorno per giorno</h2><p>Colonne: ore UTC. Chiaro = poche/nessuna stazione; scuro = più stazioni. Passare sulle celle per leggere i conteggi. Tutti i valori sono nel CSV.</p><svg viewBox="0 0 735 {len(days)*30+40}" role="img" aria-label="Matrice della disponibilità oraria">{cells}</svg></section>'
        )
        irregular = [r for r in rows if r['cadence_seconds'] == 3600]
        if irregular:
            parts.append(
                '<section><h2>Attenzione: passo prevalente non significa serie regolare</h2>'
                + table(
                    [
                        'Stazione',
                        'Osservazioni',
                        'Intervalli pari alla moda %',
                        'Timestamp fuori fase',
                    ],
                    [
                        (
                            r['display_name'],
                            r['observations'],
                            round(100 * r['modal_gap_share'], 1),
                            r['off_grid'],
                        )
                        for r in irregular
                    ],
                )
                + '<p>Queste serie hanno moda oraria; la quota degli intervalli modali e i punti fuori fase mostrano quanto il calendario effettivo sia regolare. Non sono automaticamente reti con acquisizione nominale oraria.</p></section>'
            )
        worst = sorted(
            rows,
            key=lambda r: (
                r['grid_coverage_pct'] if r['grid_coverage_pct'] is not None else -1
            ),
        )[:12]
        parts.append(
            '<section><h2>Priorità di verifica delle lacune</h2>'
            + table(
                [
                    'Stazione',
                    'Passo min',
                    'Copertura griglia inferita %',
                    'Massimo intervallo h',
                ],
                [
                    (
                        r['display_name'],
                        r['cadence_seconds'] / 60 if r['cadence_seconds'] else '—',
                        r['grid_coverage_pct'],
                        (
                            round(r['max_gap_seconds'] / 3600, 2)
                            if r['max_gap_seconds']
                            else '—'
                        ),
                    )
                    for r in worst
                ],
            )
            + '<p>Copertura = timestamp sulla fase modale / slot attesi nella finestra globale. Include i bordi senza dati. Le assenze sono rispetto a una griglia <em>inferita</em>: non sono guasti accertati né una misura ufficiale della completezza della rete. Off-grid, parità della moda e intervalli interni sono esportati separatamente.</p></section>'
        )
        elevations = [r['elevation'] for r in rows if r['elevation'] is not None]
        lon0, lon1 = min(r['lon'] for r in rows), max(r['lon'] for r in rows)
        lat0, lat1 = min(r['lat'] for r in rows), max(r['lat'] for r in rows)
        points = ''.join(
            f'<circle cx="{45+(r["lon"]-lon0)/max(lon1-lon0,0.001)*640:.2f}" cy="{310-(r["lat"]-lat0)/max(lat1-lat0,0.001)*270:.2f}" r="3" fill="#237d91"><title>{html.escape(r["display_name"])} · {r["grid_coverage_pct"]}%</title></circle>'
            for r in rows
        )
        parts.append(
            f'<section><h2>Distribuzione geografica e quota</h2><p>Coordinate EPSG:4326. Diagramma longitudine/latitudine senza base cartografica; non usare per misurare distanze. Nessuna classificazione urbana/rurale è ancora disponibile.</p><svg viewBox="0 0 740 355" role="img" aria-label="Distribuzione delle stazioni in longitudine e latitudine">{points}<text x="45" y="340">Longitudine {lon0:.3f} → {lon1:.3f}°E; latitudine {lat0:.3f} → {lat1:.3f}°N</text></svg><p>Quote disponibili: {len(elevations)}/{len(rows)}'
            + (
                f'; intervallo {min(elevations):.0f}–{max(elevations):.0f} m.'
                if elevations
                else '.'
            )
            + '</p></section>'
        )
    links = ''.join(
        f'<li><a href="{url}">{html.escape(name)}</a></li>'
        for name, url in SOURCES.items()
    )
    return (
        '''<!doctype html><html lang="it"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>UHAI · Rapporto temperature</title><style>
body{font:17px/1.55 system-ui,sans-serif;color:#193343;background:#edf3f5;margin:0}main{max-width:1080px;margin:auto;padding:40px 24px}h1{font-size:40px;line-height:1.15}h2{font-size:25px}section{background:white;padding:24px 30px;margin:20px 0;border-radius:12px}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:9px;border-bottom:1px solid #dae4e8}th{background:#edf3f5}.cards{display:flex;gap:20px;flex-wrap:wrap}.cards div{background:#e7f4f2;padding:16px;flex:1}.cards b{font-size:30px;display:block}svg{width:100%;font-size:12px}code{font-size:14px;overflow-wrap:anywhere}a{color:#176c86}footer{font-size:12px;overflow-wrap:anywhere}@media print{body{background:white;font-size:11pt}main{padding:0}section{break-inside:avoid;padding:12px 0}h1{font-size:28pt}a{color:inherit}} </style><main><p>UHAI / SPRINT · AUDIT DELLE TEMPERATURE</p><h1>Prima di interpolare:<br>quali misure possiamo confrontare?</h1>'''
        + f'''<p>Preparato per il confronto con Franco · estrazione {data['generated_at'][:10]}<br>Campione analizzato: <strong>{data['window_start']} ≤ t &lt; {data['window_end_exclusive']}</strong> (UTC).</p>
<section><h2>Che cosa dimostra questo rapporto</h2><p>Descrive il contenuto del database locale, senza interpolazioni, riempimento dei vuoti o scritture nel database. Le conclusioni riguardano soltanto questa finestra: non sono una climatologia, una tendenza climatica né una validazione della rete.</p><p>La compatibilità dichiarata nei metadati va confermata con il fornitore, in particolare il trattamento del segnale del sensore e l’eventuale media interna prima dell’esportazione.</p></section>'''
        + ''.join(parts)
        + '''<section><h2>Decisioni proposte per la call</h2><ol><li>Confermare con Franco e il fornitore la semantica “istantanea” e l'altezza di misura; distinguere cadenza di trasmissione da elaborazione del sensore.</li><li>Concordare area pilota e griglia temporale usando la copertura effettiva; confrontare un insieme fisso di stazioni, senza sostituzioni temporali implicite.</li><li>Verificare qualità, quote e rappresentatività dei siti; le anomalie di copertura non dimostrano guasti.</li><li>Acquisire e valutare CORINE Land Cover per l'area scelta, mantenendo anno e scala. Urbanità e riferimento rurale restano da definire.</li><li>Solo dopo: confronto tra metodi di interpolazione con validazione su stazioni escluse. Separare temperatura dell'aria, LST e differenziale UHI.</li></ol></section><section><h2>Metodo e riproducibilità</h2><p>Una transazione PostgreSQL REPEATABLE READ, READ ONLY; ordinamento deterministico delle osservazioni e impronta SHA-256. Finestra semiaperta [inizio,fine). Timestamp deduplicati per stazione e contesto per il conteggio temporale. Contesti diversi mai sommati nelle analisi di simultaneità. Valori in °C: la conversione K − 273,15 dal descrittore BUFR B12101 avviene nell'importer. Valori non finiti esclusi dagli estremi ma conteggiati nel CSV. Il numero di stazioni non misura da solo l'adeguatezza spaziale.</p><p>Le griglie sono ancorate alle ore UTC (trioraria: 00,03,…,21). In Europa/Roma, nel periodo di agosto, l'ora civile è UTC+2. Il dataset non contiene un calendario nominale di acquisizione: tutte le stime di cadenza sono diagnostiche.</p><p>File allegati: <a href="summary.json">risultati JSON</a>, <a href="stations.csv">audit per stazione</a>, <a href="availability.csv">disponibilità per istante</a>, <a href="daily.csv">conteggi giornalieri</a>. I risultati generati restano in data/, esclusa da Git.</p><h3>Fonti</h3><ul>'''
        + links
        + '''</ul><p>Le convenzioni di livello e timerange della corrispondenza importata provengono da DB-All.e; non sono dedotte dai valori né confuse con la sola BUFR Table B. Il riferimento dell'unità K è il catalogo WMO locale già verificato nel progetto; il registry online non era accessibile durante questa analisi.</p></section>'''
        + f'<footer>SHA-256 osservazioni: {data["observation_sha256"]}<br>Script SHA-256: {data["script_sha256"]}<br>Git HEAD di riferimento (lo script può essere non committato): {data["git_head"]}</footer></main></html>'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--start',
        help='Inclusive ISO timestamp with UTC offset; default first data day 00 UTC',
    )
    parser.add_argument(
        '--end',
        help='Exclusive ISO timestamp with UTC offset; default day after last data day 00 UTC',
    )
    parser.add_argument(
        '--output', type=Path, default=ROOT / 'data/reports/temperature-audit'
    )
    parser.add_argument(
        '--source-jsonl',
        type=Path,
        help='Optional original JSONL for temporal count reconciliation',
    )
    args = parser.parse_args()
    data = audit(args.start, args.end)
    if args.source_jsonl:
        data['source_verification'] = verify_source(args.source_jsonl, data)
    data['station_metadata_sha256'] = hashlib.sha256(
        json.dumps(data['stations'], sort_keys=True, default=str).encode()
    ).hexdigest()
    data['catalog_sha256'] = hashlib.sha256(
        (ROOT / 'importers/catalogs/wmo-bufr-table-b.json').read_bytes()
    ).hexdigest()
    data['script_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    data['git_head'] = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True
    ).strip()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'summary.json').write_text(
        json.dumps(data, default=str, ensure_ascii=False, indent=2, allow_nan=False)
        + '\n'
    )
    write_csv(args.output / 'stations.csv', data['stations'])
    write_csv(args.output / 'availability.csv', data['slots'])
    write_csv(
        args.output / 'daily.csv',
        [
            dict(
                context=g['context'],
                station_pkid=s['pkid'],
                station=s['display_name'],
                day=d,
                observations=n,
            )
            for g in data['daily']
            for s in g['stations']
            for d, n in zip(g['days'], s['counts'])
        ],
    )
    (args.output / 'report.html').write_text(report(data), encoding='utf-8')
    print(
        json.dumps(
            {k: data[k] for k in ['window_start', 'window_end_exclusive', 'contexts']},
            default=str,
            indent=2,
        )
    )
    print(f'Report: {args.output.resolve()}/report.html')


if __name__ == '__main__':
    main()
