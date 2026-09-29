"""Read-only cartographic view of imported municipal parts; originals stay in EPSG:3003."""
import json


async def list_municipalities(conn):
    # Collect (not dissolve) disjoint source parts into one feature per municipality.
    # Simplification is for display only, in source metres, before RFC 7946 reprojection.
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT codcom, coalesce(min(nome), codcom) AS display_name, min(codcatasto) AS cadastral_code,
                   min(codprov) AS province_code, min(sigla_prov) AS province,
                   min(distr_asl) AS health_district, min(asl) AS health_authority,
                   count(*) AS source_part_count,
                   ST_AsGeoJSON(ST_Transform(ST_Multi(ST_CollectionExtract(
                       ST_Collect(ST_SimplifyPreserveTopology(geom, 20)), 3)), 4326), 7) AS geometry
            FROM uhai.comu_geom
            WHERE geom IS NOT NULL AND codcom IS NOT NULL
            GROUP BY codcom ORDER BY min(nome), codcom
        """)
        rows = await cur.fetchall()
    return {'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'id': row['codcom'], 'geometry': json.loads(row['geometry']),
         'properties': {key: value for key, value in row.items() if key != 'geometry'}}
        for row in rows],
        'metadata': {'source_table': 'uhai.comu_geom', 'source_crs': 'EPSG:3003',
                     'output_crs': 'EPSG:4326', 'simplification_metres': 20}}
