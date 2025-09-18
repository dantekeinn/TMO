from flask import Flask, render_template, request, send_file, redirect, url_for
import pandas as pd
from datetime import datetime
import os, shutil, re, unicodedata

app = Flask(__name__)

# --------------------------
# Carpetas
# --------------------------
BASE_DIR       = os.path.abspath(os.path.dirname(__file__))
TEMPLATES_DIR  = os.path.join(BASE_DIR, 'templates')

DATA_BASELINE = os.path.join('data', 'baseline')      # nomina_base.xlsx, objetivos_base.xlsx
DATA_ARCHIVE  = os.path.join('data', 'archive')       # copias con timestamp
UPLOADS_ROOT  = os.path.join('uploads')               # ingestas por timestamp
UPLOADS_CURR  = os.path.join(UPLOADS_ROOT, 'current') # última ingesta (dashboard)
for d in [DATA_BASELINE, DATA_ARCHIVE, UPLOADS_ROOT, UPLOADS_CURR]:
    os.makedirs(d, exist_ok=True)

def has_template(name: str) -> bool:
    """Chequeo simple para evitar romper rutas si la plantilla no existe."""
    return os.path.isfile(os.path.join(TEMPLATES_DIR, name))

# --------------------------
# Helpers de IO
# --------------------------
def leer_df(path):
    if not os.path.isfile(path):
        return pd.DataFrame()
    if path.lower().endswith('.csv'):
        for enc in ('utf-8', 'latin-1', 'iso-8859-1'):
            try:
                return pd.read_csv(path, encoding=enc)
            except Exception:
                pass
        return pd.read_csv(path)
    return pd.read_excel(path)

def archive_copy(src_path, logical_name):
    """Copia con timestamp a data/archive/ (logical_name: 'nomina'|'objetivos')."""
    if not os.path.isfile(src_path):
        return
    ts = datetime.now().strftime('%Y%m%d-%H%M%S')
    _, ext = os.path.splitext(src_path)
    dest = os.path.join(DATA_ARCHIVE, f"{logical_name}_{ts}{ext or '.xlsx'}")
    shutil.copyfile(src_path, dest)

# --------------------------
# Claves & tiempos
# --------------------------
def _norm_key(x):
    if pd.isna(x): return None
    s = str(x).strip()
    if s.endswith('.0'): s = s[:-2]
    s = s.replace('\u00A0', ' ').strip()
    return s if s else None

def hhmmss_a_seg(x):
    try:
        parts = str(x).split(':')
        if len(parts) == 3:
            h, m, s = map(int, parts)
            return h*3600 + m*60 + s
        return float(x)
    except Exception:
        return None

# --------------------------
# Nómina y ACTIVO
# --------------------------
def _normalizar_activo_series(s: pd.Series) -> pd.Series:
    if s is None:
        return pd.Series([True]*0)
    def _to_bool(v):
        if pd.isna(v): return False
        sv = str(v).strip().upper()
        if sv in ("SI","SÍ","SÍ","1","TRUE","ACTIVO","ALTA","Y","YES"): return True
        if sv in ("NO","0","FALSE","INACTIVO","BAJA","N","NOT"): return False
        try:
            f = float(sv.replace(',','.'))
            return f != 0.0
        except:
            return False
    return s.map(_to_bool)

def normalizar_nomina(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty: return df
    df = df.copy()
    df.rename(columns={c: str(c).strip() for c in df.columns}, inplace=True)
    df.columns = [c.upper() for c in df.columns]
    if ' SUPERIOR' in df.columns: df.rename(columns={' SUPERIOR': 'SUPERVISOR'}, inplace=True)
    if 'SUPERIOR' in df.columns: df.rename(columns={'SUPERIOR': 'SUPERVISOR'}, inplace=True)
    if 'USUARIO' in df.columns: df['USUARIO_KEY'] = df['USUARIO'].apply(_norm_key)
    else: df['USUARIO_KEY'] = None
    if 'ACTIVO' in df.columns: df['ACTIVO_NORM'] = _normalizar_activo_series(df['ACTIVO'])
    else: df['ACTIVO_NORM'] = True
    return df

# --------------------------
# TRF mapping
# --------------------------
def _to_pct(x):
    """Convierte '12.3%' o '12,3' a float 12.3"""
    if pd.isna(x): return None
    s = str(x).strip().replace('%','').replace(',','.')
    try: return float(s)
    except: return None

def mapear_trf(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty: return df
    d = df.copy()
    d.rename(columns={c: str(c).strip() for c in d.columns}, inplace=True)
    ren_map = {
        'Nombre': 'NOMBRE',
        'Break': 'BREAK',
        'Coaching': 'COACHING',
        'ACW': 'ACW',
        '% ACW': 'ACW_PCT_RAW',   # <-- porcentaje (si existe)
        'Hold': 'HOLD',
        'Transferencias': 'TRANSF',
        'Llamadas': 'ATN',
        'TMO': 'TMO',
        'Login Time': 'LOGUEO'
    }
    d.rename(columns={k: v for k, v in ren_map.items() if k in d.columns}, inplace=True)

    if 'Employee Id' in d.columns:
        d.rename(columns={'Employee Id': 'EMP_ID_SRC'}, inplace=True)

    emp_src = d['EMP_ID_SRC'].apply(_norm_key) if 'EMP_ID_SRC' in d.columns else None
    emp_existing = d['EMP_ID'].apply(_norm_key) if 'EMP_ID' in d.columns else None
    if emp_src is not None: d['EMP_ID'] = emp_src
    elif emp_existing is not None: d['EMP_ID'] = emp_existing
    else: d['EMP_ID'] = None
    if 'EMP_ID_SRC' in d.columns: d.drop(columns=['EMP_ID_SRC'], inplace=True)

    d['TMO_SEG'] = d['TMO'].apply(hhmmss_a_seg) if 'TMO' in d.columns else pd.NA

    defaults = {'BREAK':'00:00:00','COACHING':'00:00:00','ACW':'00:00:00','HOLD':'00:00:00','TRANSF':0,'ATN':0,'LOGUEO':'00:00:00'}
    for col, default in defaults.items():
        d[col] = d[col].fillna(default) if col in d.columns else default

    # % ACW → número 0..100 si existe
    if 'ACW_PCT_RAW' in d.columns:
        d['ACW_PCT_RAW'] = d['ACW_PCT_RAW'].map(_to_pct)

    if 'NOMBRE' not in d.columns: d['NOMBRE'] = pd.NA
    return d

# --------------------------
# Parser de Objetivos.xlsx
# --------------------------
SERVICE_ALIAS = {
    'SOPORTE-INTERNET': 'INTERNET',
    'SOPORTE INTERNET': 'INTERNET',
    'SOPORTE-FLOW': 'FLOW',
    'SOPORTE FLOW': 'FLOW',
    'SOPORTE-CATV': 'CATV',
    'SOPORTE CATV': 'CATV',
    'SOPORTE-MOVIL': 'MOVIL',
    'SOPORTE MOVIL': 'MOVIL',
}

def _strip_accents(s: str) -> str:
    if s is None: return ''
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')

def _norm_text(s: str) -> str:
    s = _strip_accents(str(s)).upper()
    s = s.replace('-', ' ')
    s = re.sub(r'[^A-Z0-9 %]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def _upper(x):
    try: return str(x).strip().upper()
    except Exception: return None

def _to_num(x):
    if pd.isna(x): return None
    s = str(x).strip().upper()
    if s == 'MAX': return float('inf')
    try: return float(s)
    except Exception: return None

def parse_objetivos_formato_bloques(df_raw: pd.DataFrame) -> pd.DataFrame:
    """ Devuelve filas: SERVICIO_KEY | DESDE | HASTA | COLOR (para servicios) """
    if df_raw is None or df_raw.empty:
        return pd.DataFrame(columns=['SERVICIO_KEY','DESDE','HASTA','COLOR'])
    df = df_raw.copy()
    cols = list(df.columns)
    df.rename(columns={c: chr(ord('A')+i) for i,c in enumerate(cols)}, inplace=True)

    rows = []
    i, n = 0, len(df)
    while i < n:
        a = df.at[i,'A'] if 'A' in df.columns else None
        a_u = _upper(a)

        # ignorar títulos de métricas globales
        if a_u and a_u not in ('DESDE','BREAK','% ACW','ACW','HOLD'):
            if i+1 < n:
                a1 = _upper(df.at[i+1,'A']); b1 = _upper(df.at[i+1,'B']); c1 = _upper(df.at[i+1,'C'])
                if a1 == 'DESDE' and b1 == 'HASTA' and c1 == 'COLOR':
                    j = i+2
                    while j < n:
                        a2 = df.at[j,'A']; b2 = df.at[j,'B']; c2 = df.at[j,'C']
                        if (pd.isna(a2) and pd.isna(b2) and pd.isna(c2)): break
                        rows.append({
                            'SERVICIO_KEY': _norm_text(a_u),
                            'DESDE': _to_num(a2),
                            'HASTA': _to_num(b2),
                            'COLOR': _upper(c2)
                        })
                        j += 1
                    i = j
                    continue
        i += 1

    # 🔧 siempre con columnas definidas
    out = pd.DataFrame(rows, columns=['SERVICIO_KEY','DESDE','HASTA','COLOR'])
    return out.dropna(subset=['SERVICIO_KEY','DESDE','HASTA','COLOR'], how='any')


def parse_objetivos_metricas(df_raw: pd.DataFrame) -> dict:
    """
    Busca secciones globales: BREAK / ACW / HOLD y/o '% ACW' (cada una seguida por fila 'DESDE HASTA COLOR')
    Devuelve p.ej.:
      {'BREAK':{'DESDE': 300,'HASTA':480}, 'ACW':{...}}  o  {'ACW_PCT':{...}} si el bloque es de porcentaje.
    """
    res = {}
    if df_raw is None or df_raw.empty: return res
    df = df_raw.copy()
    cols = list(df.columns)
    df.rename(columns={c: chr(ord('A')+i) for i,c in enumerate(cols)}, inplace=True)

    def _collect_for(label):
        out = pd.DataFrame(columns=['DESDE','HASTA','COLOR'])
        for i in range(len(df)-1):
            a = _upper(df.at[i,'A']) if 'A' in df.columns else None
            if a in (label,):
                a1 = _upper(df.at[i+1,'A']); b1 = _upper(df.at[i+1,'B']); c1 = _upper(df.at[i+1,'C'])
                if a1 == 'DESDE' and b1 == 'HASTA' and c1 == 'COLOR':
                    j = i+2
                    rows = []
                    while j < len(df):
                        a2 = df.at[j,'A']; b2 = df.at[j,'B']; c2 = df.at[j,'C']
                        if (pd.isna(a2) and pd.isna(b2) and pd.isna(c2)): break
                        rows.append({'DESDE': _to_num(a2), 'HASTA': _to_num(b2), 'COLOR': _upper(c2)})
                        j += 1
                    tmp = pd.DataFrame(rows).dropna(subset=['DESDE','HASTA','COLOR'])
                    if not tmp.empty: out = tmp
                    break
        return out

    for label in ('BREAK','% ACW','ACW','HOLD'):
        dfm = _collect_for(label)
        if dfm.empty: continue
        verdes = dfm[dfm['COLOR']=='VER'].copy()
        if verdes.empty: continue
        verdes.sort_values('HASTA', inplace=True)
        row = verdes.iloc[-1]
        if label == '% ACW':
            key = 'ACW_PCT'   # porcentaje
        else:
            key = 'ACW' if 'ACW' in label else label
        res[key] = {'DESDE': float(row['DESDE']), 'HASTA': float(row['HASTA'])}
    return res

def normalizar_objetivos(df_raw: pd.DataFrame):
    """
    Devuelve:
      - objetivos_serv: DataFrame [SERVICIO_KEY, DESDE, HASTA] (rango VER por servicio)
      - objetivos_met:  dict {'BREAK':{...}, 'ACW':{...} o 'ACW_PCT':{...}, 'HOLD':{...}}
    """
    blocks = parse_objetivos_formato_bloques(df_raw)
    if blocks.empty:
        objetivos_serv = pd.DataFrame(columns=['SERVICIO_KEY','DESDE','HASTA'])
    else:
        verdes = blocks[blocks['COLOR']=='VER'].copy()
        verdes.sort_values(['SERVICIO_KEY','HASTA'], inplace=True)
        verdes = verdes.groupby('SERVICIO_KEY', as_index=False).tail(1)
        verdes['DESDE'] = pd.to_numeric(verdes['DESDE'], errors='coerce')
        verdes['HASTA'] = pd.to_numeric(verdes['HASTA'], errors='coerce')
        verdes['SERVICIO_KEY'] = verdes['SERVICIO_KEY'].apply(_norm_text)
        objetivos_serv = verdes[['SERVICIO_KEY','DESDE','HASTA']].reset_index(drop=True)

    objetivos_met = parse_objetivos_metricas(df_raw)
    return objetivos_serv, objetivos_met

def _tokens(s: str):
    return set(_norm_text(s).split()) if s else set()

def _match_servicio(servicio_val: str, objetivos_df: pd.DataFrame):
    """Alias → exacto → substring → tokens."""
    if objetivos_df is None or objetivos_df.empty or pd.isna(servicio_val): return None
    s_raw = str(servicio_val)
    alias_key = SERVICE_ALIAS.get(s_raw) or SERVICE_ALIAS.get(_norm_text(s_raw))
    if alias_key:
        row = objetivos_df[objetivos_df['SERVICIO_KEY'] == _norm_text(alias_key)]
        if not row.empty: return row.iloc[0]
    s_norm = _norm_text(s_raw)
    row = objetivos_df[objetivos_df['SERVICIO_KEY'] == s_norm]
    if not row.empty: return row
    for _, r in objetivos_df.iterrows():  # substring
        key = r['SERVICIO_KEY']
        if key and key in s_norm: return r
    s_tok = _tokens(s_norm)               # token match
    for _, r in objetivos_df.iterrows():
        key = r['SERVICIO_KEY']
        if key and _tokens(key).issubset(s_tok): return r
    return None

def clasificar_por_objetivos_avanzado(servicio, tmo_seg, objetivos_df):
    try:
        if objetivos_df is None or objetivos_df.empty or pd.isna(tmo_seg): return 'Sin objetivo'
        fila = _match_servicio(servicio, objetivos_df)
        if fila is None: return 'Sin objetivo'
        desde = float(fila['DESDE']) if pd.notna(fila['DESDE']) else None
        hasta = float(fila['HASTA']) if pd.notna(fila['HASTA']) else None
        if desde is None or hasta is None: return 'Sin objetivo'
        t = float(tmo_seg)
        if t < desde: return 'Debajo'
        if t <= hasta: return 'Óptimo'
        return 'Encima'
    except Exception:
        return 'Sin objetivo'

def clasificar_por_rango(valor, rango: dict):
    """Debajo/Óptimo/Encima usando {'DESDE':x,'HASTA':y} (valor puede ser seg o %)"""
    try:
        if rango is None or valor is None or pd.isna(valor): return 'Sin objetivo'
        desde = float(rango.get('DESDE', float('nan')))
        hasta = float(rango.get('HASTA', float('nan')))
        if pd.isna(desde) or pd.isna(hasta): return 'Sin objetivo'
        v = float(valor)
        if v < desde: return 'Debajo'
        if v <= hasta: return 'Óptimo'
        return 'Encima'
    except Exception:
        return 'Sin objetivo'

# --------------------------
# Loaders
# --------------------------
def load_baseline():
    nomina = normalizar_nomina(leer_df(os.path.join(DATA_BASELINE, 'nomina_base.xlsx')))
    objetivos_raw = leer_df(os.path.join(DATA_BASELINE, 'objetivos_base.xlsx'))
    objetivos_serv, objetivos_met = normalizar_objetivos(objetivos_raw)
    return nomina, objetivos_serv, objetivos_met

def load_current_ingesta():
    tmo_path = os.path.join(UPLOADS_CURR, 'tmo.csv')
    return leer_df(tmo_path)

# --------------------------
# Rutas: carga & ingesta
# --------------------------
@app.route('/datos', methods=['GET','POST'])
def datos():
    if request.method == 'POST':
        nom_file = request.files.get('nomina_base')
        if nom_file and nom_file.filename:
            dest = os.path.join(DATA_BASELINE, 'nomina_base.xlsx')
            if os.path.isfile(dest): archive_copy(dest, 'nomina')
            nom_file.save(dest)
        obj_file = request.files.get('objetivos_base')
        if obj_file and obj_file.filename:
            dest = os.path.join(DATA_BASELINE, 'objetivos_base.xlsx')
            if os.path.isfile(dest): archive_copy(dest, 'objetivos')
            obj_file.save(dest)
        return redirect(url_for('datos'))

    nomina, objetivos_serv, _objetivos_met = load_baseline()
    estado = {
        'nomina_ok': os.path.isfile(os.path.join(DATA_BASELINE, 'nomina_base.xlsx')),
        'objetivos_ok': os.path.isfile(os.path.join(DATA_BASELINE, 'objetivos_base.xlsx')),
        'nom_cols': list(nomina.columns) if not nomina.empty else [],
        'obj_cols': list(objetivos_serv.columns) if not objetivos_serv.empty else [],
        'nom_rows': len(nomina),
        'obj_rows': len(objetivos_serv) if not objetivos_serv.empty else 0
    }
    return render_template('datos.html', estado=estado)

@app.route('/ingesta', methods=['GET','POST'])
def ingesta():
    if request.method == 'POST':
        f = request.files.get('calculator')
        if not f or not f.filename:
            return render_template('ingesta.html', msg='Subí un archivo .csv del Calculator.'), 400
        ext = os.path.splitext(f.filename)[1].lower()
        if ext != '.csv':
            return render_template('ingesta.html', msg='El archivo debe ser .csv'), 400
        # guardo corrida
        ts = datetime.now().strftime('%Y%m%d-%H%M%S')
        run_dir = os.path.join(UPLOADS_ROOT, ts)
        os.makedirs(run_dir, exist_ok=True)
        run_path = os.path.join(run_dir, 'tmo.csv')
        f.save(run_path)
        # actualizo "current"
        curr_path = os.path.join(UPLOADS_CURR, 'tmo.csv')
        os.makedirs(UPLOADS_CURR, exist_ok=True)
        shutil.copyfile(run_path, curr_path)
        return redirect(url_for('dashboard'))
    return render_template('ingesta.html', msg=None)

# --------------------------
# Dashboard (TMO)
# --------------------------
@app.route('/dashboard', methods=['GET'])
def dashboard():
    nomina, objetivos_serv, objetivos_met = load_baseline()
    tmo_raw = load_current_ingesta()
    tmo = mapear_trf(tmo_raw)

    # Consolidación defensiva si hay columnas EMP_ID duplicadas
    if (tmo.columns == 'EMP_ID').sum() > 1:
        emp_df = tmo.loc[:, tmo.columns == 'EMP_ID'].copy()
        for c in emp_df.columns: emp_df[c] = emp_df[c].apply(_norm_key)
        tmo_single = emp_df.bfill(axis=1).iloc[:, 0]
        tmo = tmo.loc[:, ~(tmo.columns == 'EMP_ID')].copy()
        tmo['EMP_ID'] = tmo_single

    # Enriquecer con Nómina y filtrar activos
    if not tmo.empty and not nomina.empty:
        nom = normalizar_nomina(nomina)
        merged = tmo.merge(
            nom[['USUARIO_KEY','USUARIO','NOMBRE','SUPERVISOR','SERVICIO','ACTIVO_NORM']].rename(columns={'NOMBRE':'NOMBRE_NOM'}),
            how='left', left_on='EMP_ID', right_on='USUARIO_KEY'
        )
        for c in ['SERVICIO','SUPERVISOR']:
            col_y = f'{c}_y'
            if col_y in merged.columns:
                merged[c] = merged[c].where(merged[c].notna(), merged[col_y])
                merged.drop(columns=[col_y], inplace=True, errors='ignore')
            col_x = f'{c}_x'
            if col_x in merged.columns:
                merged.rename(columns={col_x:c}, inplace=True)
        if 'NOMBRE' in merged.columns:
            merged['NOMBRE'] = merged['NOMBRE'].where(merged['NOMBRE'].notna(), merged['NOMBRE_NOM'])
        else:
            merged['NOMBRE'] = merged['NOMBRE_NOM']
        if 'USUARIO' not in merged.columns:
            merged['USUARIO'] = merged['USUARIO_KEY']
        if 'ACTIVO_NORM' in merged.columns:
            merged = merged[merged['ACTIVO_NORM'] == True]
        merged.drop(columns=['USUARIO_KEY','NOMBRE_NOM'], inplace=True, errors='ignore')
        tmo = merged

    for c in ['SERVICIO','SUPERVISOR','NOMBRE']:
        if c not in tmo.columns: tmo[c] = pd.NA

    # ===========================
    # Clasificaciones
    # ===========================
    # 1) TMO por servicio
    tmo['Resultado'] = tmo.apply(
        lambda r: clasificar_por_objetivos_avanzado(r.get('SERVICIO'), r.get('TMO_SEG'), objetivos_serv),
        axis=1
    )

    # 2) BREAK / ACW / HOLD
    def _sec(col):
        if col not in tmo.columns: return pd.Series([None]*len(tmo))
        try:
            td = pd.to_timedelta(tmo[col], errors='coerce')
            return td.dt.total_seconds()
        except Exception:
            return pd.to_numeric(tmo[col], errors='coerce')

    break_seg = _sec('BREAK')
    acw_seg   = _sec('ACW')
    hold_seg  = _sec('HOLD')

    acw_pct = tmo['ACW_PCT_RAW'] if 'ACW_PCT_RAW' in tmo.columns else pd.Series([None]*len(tmo))

    rng_break   = objetivos_met.get('BREAK')
    rng_hold    = objetivos_met.get('HOLD')
    rng_acw_t   = objetivos_met.get('ACW')      # ACW en tiempo
    rng_acw_pct = objetivos_met.get('ACW_PCT')  # ACW en porcentaje

    tmo['_RES_BREAK'] = [clasificar_por_rango(v, rng_break) for v in break_seg] if rng_break else 'Sin objetivo'
    tmo['_RES_HOLD']  = [clasificar_por_rango(v, rng_hold)  for v in hold_seg]  if rng_hold  else 'Sin objetivo'

    # ACW: prioriza tiempo; si no hay rango de tiempo, usa el de porcentaje si existe
    if rng_acw_t:
        tmo['_RES_ACW'] = [clasificar_por_rango(v, rng_acw_t) for v in acw_seg]
    elif rng_acw_pct:
        tmo['_RES_ACW'] = [clasificar_por_rango(v, rng_acw_pct) for v in acw_pct]
    else:
        tmo['_RES_ACW'] = 'Sin objetivo'

    # Filtrar filas sin info útil
    def _has_info(row):
        nombre_ok = pd.notna(row.get('NOMBRE'))
        servicio_ok = pd.notna(row.get('SERVICIO'))
        tmo_ok = pd.notna(row.get('TMO_SEG')) and float(row.get('TMO_SEG') or 0) > 0
        atn_ok = float(row.get('ATN') or 0) > 0 if 'ATN' in tmo.columns else False
        log_ok = None
        if 'LOGUEO' in tmo.columns:
            try:
                td = pd.to_timedelta(row.get('LOGUEO')); log_ok = td.total_seconds() > 0
            except: log_ok = False
        return (nombre_ok or servicio_ok) and (tmo_ok or atn_ok or (log_ok is True))
    if not tmo.empty:
        tmo = tmo[tmo.apply(_has_info, axis=1)]

    # Tabla principal
    tabla = tmo.copy()
    if 'TMO_SEG' in tabla.columns:
        tabla['TMO'] = pd.to_numeric(tabla['TMO_SEG'], errors='coerce').fillna(0).astype(int)

    preferidas = [
        'SERVICIO','SUPERVISOR','NOMBRE','TMO','BREAK','COACHING','ACW','HOLD','TRANSF','ATN','LOGUEO','Resultado',
        '_RES_BREAK','_RES_ACW','_RES_HOLD'
    ]
    cols_present = [c for c in preferidas if c in tabla.columns]
    tabla = tabla[cols_present].copy()
    for c in preferidas:
        if c not in tabla.columns: tabla[c] = pd.NA
    if 'SERVICIO' in tabla.columns and 'TMO' in tabla.columns:
        tabla.sort_values(['SERVICIO','TMO'], inplace=True, ignore_index=True)

    # KPI
    kpi = {'agentes': len(tabla) if not tabla.empty else 0}

    # Sidebar — ocultar RRSS
    resumen_lideres = []
    def _es_rrss(nombre_serv):
        if pd.isna(nombre_serv): return False
        s = str(nombre_serv).strip().upper()
        return "RRSS" in s or "SOPORTE-RRSS" in s or "SOPORTE RRSS" in s

    if not tmo.empty and 'SERVICIO' in tmo.columns and 'SUPERVISOR' in tmo.columns:
        grp = tmo.groupby(['SERVICIO','SUPERVISOR'], dropna=True)['TMO_SEG'].mean().reset_index()
        grp['TMO_SEG'] = grp['TMO_SEG'].round(0).astype('Int64')
        grp['Resultado'] = grp.apply(lambda r: clasificar_por_objetivos_avanzado(r['SERVICIO'], r['TMO_SEG'], objetivos_serv), axis=1)
        skill_avg = tmo.groupby('SERVICIO', dropna=True)['TMO_SEG'].mean().round(0).astype('Int64').to_dict()
        for serv in sorted(grp['SERVICIO'].dropna().unique()):
            if _es_rrss(serv): continue
            sub = grp[grp['SERVICIO'] == serv].sort_values('TMO_SEG')
            lideres = [{'lider': row['SUPERVISOR'] or '-', 'tmo': int(row['TMO_SEG']), 'resultado': row['Resultado']}
                       for _, row in sub.iterrows()]
            prom = int(skill_avg.get(serv, 0)) if serv in skill_avg else 0
            prom_res = clasificar_por_objetivos_avanzado(serv, prom, objetivos_serv)
            resumen_lideres.append({'servicio': serv,'prom_servicio': prom,'resultado_prom': prom_res,'lideres': lideres})

    display_map = {
        'SERVICIO':'SKILL','SUPERVISOR':'LIDER','NOMBRE':'NOMBRE','TMO':'TMO (seg)',
        'BREAK':'BREAK','COACHING':'COACHING','ACW':'ACW','HOLD':'HOLD',
        'TRANSF':'TRANSF','ATN':'ATN','LOGUEO':'LOGUEO','Resultado':'Resultado',
        '_RES_BREAK':'_RES_BREAK','_RES_ACW':'_RES_ACW','_RES_HOLD':'_RES_HOLD'
    }
    columnas = [c for c in ['SKILL','LIDER','NOMBRE','TMO (seg)','BREAK','COACHING','ACW','HOLD','TRANSF','ATN','LOGUEO','Resultado']
                if c in display_map.values()]
    tabla_display = tabla.rename(columns={k:v for k,v in display_map.items() if k in tabla.columns})
    hora = datetime.now().strftime('%H:%M:%S')

    return render_template('panel.html',
                           columnas=columnas,
                           tabla=tabla_display.to_dict(orient='records'),
                           kpi=kpi,
                           resumen_lideres=resumen_lideres,
                           hora_actual=hora)

# --------------------------
# Panel (alias de dashboard)  ✅ NUEVO
# --------------------------
@app.route('/panel', methods=['GET'])
def panel_view():
    return dashboard()

# --------------------------
# Landing del MENÚ + Home
# --------------------------
@app.route('/menu')
def menu_home():
    return render_template('menu_home.html')

@app.route('/')
def home():
    return redirect(url_for('menu_home'))

# --------------------------
# Alias / accesos rápidos
# --------------------------
@app.route('/tmo')
def tmo_view():
    # redirige al panel ✅
    return redirect(url_for('panel_view'))

@app.route('/dashboard_alias')
def dashboard_alias():
    return redirect(url_for('panel_view'))

# --------------------------
# Vistas auxiliares si existen
# --------------------------
@app.route('/nomina')
def nomina_view():
    if not has_template('nomina.html'):
        return redirect(url_for('menu_home'))
    nomina, _objetivos_serv, _objetivos_met = load_baseline()
    nom = normalizar_nomina(nomina)
    cols = [c for c in ['USUARIO','NOMBRE','SUPERVISOR','SERVICIO','ACTIVO_NORM'] if c in nom.columns]
    tabla = nom[cols].copy() if cols else nom.copy()
    return render_template("nomina.html",
                           columnas=tabla.columns.tolist(),
                           filas=tabla.to_dict(orient="records"))

@app.route('/metricas')
def metricas_view():
    if not has_template('metricas.html'):
        return redirect(url_for('menu_home'))
    nomina, objetivos_serv, objetivos_met = load_baseline()
    tmo_raw = load_current_ingesta()
    tmo = mapear_trf(tmo_raw)

    kpis = {}
    total_agentes = len(tmo) if not tmo.empty else 0
    kpis["agentes_en_ingesta"] = total_agentes

    if "TMO_SEG" in tmo.columns and not tmo.empty:
        try:
            kpis["tmo_promedio_seg"] = int(pd.to_numeric(tmo["TMO_SEG"], errors="coerce").dropna().mean())
        except Exception:
            kpis["tmo_promedio_seg"] = None

    tabla = []
    if not tmo.empty and "SERVICIO" in tmo.columns:
        grp = (tmo.groupby("SERVICIO")["TMO_SEG"]
                  .mean().round(0).astype("Int64").reset_index())
        tabla = grp.rename(columns={"SERVICIO":"Skill","TMO_SEG":"TMO promedio (seg)"}).to_dict(orient="records")

    return render_template("metricas.html", kpis=kpis, tabla=tabla)

@app.route('/gestor')
def gestor_view():
    if not has_template('gestor.html'):
        return redirect(url_for('menu_home'))
    return render_template("gestor.html")

# --------------------------
# Descarga utilitaria
# --------------------------
@app.get('/descargar')
def descargar():
    nombre = request.args.get('nombre')
    if not nombre: return 'Falta parámetro nombre',400
    path = os.path.join(DATA_BASELINE, nombre)
    if not os.path.isfile(path): return 'Archivo no encontrado',404
    return send_file(path, as_attachment=True, download_name=nombre)

if __name__=='__main__':
    app.run(debug=True)
