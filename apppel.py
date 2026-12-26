import base64
import json
import math
import os
import pandas as pd
from PIL import Image
import requests
import streamlit as st

Image.MAX_IMAGE_PIXELS = None

st.set_page_config(page_title="Mi Catálogo IMDb", page_icon="🎬", layout="wide")

EXCEL_PATH = "IMDb_Completo.xlsx"
HOJA = "Catalogo"
CARPETA_POSTERS = "posters"
ARCHIVO_VISTAS = "vistas.json"
ARCHIVO_QUIERO_VER = "quiero_ver.json"
ITEMS_POR_PAGINA = 40

# --- CONFIGURACIÓN GITHUB ---
GITHUB_TOKEN = st.secrets.get("GITHUB_TOKEN", "")
GITHUB_REPO = st.secrets.get("GITHUB_REPO", "kurtdc-design/Catalogo-pelis")


def _url_github(archivo):
    return f"https://api.github.com/repos/{GITHUB_REPO}/contents/{archivo}"


def _headers_github():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }


def cargar_lista_json(archivo, sha_key):
    """Lee un archivo JSON (vistas.json o quiero_ver.json) desde GitHub o local."""
    if GITHUB_TOKEN:
        try:
            r = requests.get(_url_github(archivo), headers=_headers_github(), timeout=15)
            if r.status_code == 200:
                data = r.json()
                st.session_state[sha_key] = data.get("sha")
                contenido = base64.b64decode(data["content"]).decode("utf-8")
                return set(json.loads(contenido))
            elif r.status_code == 404:
                st.session_state[sha_key] = None
                return set()
        except Exception as e:
            st.sidebar.warning(f"No se pudo leer {archivo} en GitHub ({e}). Usando copia local.")

    if os.path.exists(archivo):
        try:
            with open(archivo, "r", encoding="utf-8") as f:
                return set(json.loads(f))
        except Exception:
            return set()
    return set()


def guardar_lista_json(archivo, sha_key, guardadas_key, datos_set, mensaje_commit):
    """Guarda un set como JSON en local y lo sincroniza en GitHub si hay token."""
    contenido_str = json.dumps(sorted(list(datos_set)), ensure_ascii=False, indent=2)

    # Copia local de respaldo
    try:
        with open(archivo, "w", encoding="utf-8") as f:
            f.write(contenido_str)
    except Exception:
        pass

    # Sincronización con GitHub
    if GITHUB_TOKEN:
        try:
            sha = None
            r_check = requests.get(_url_github(archivo), headers=_headers_github(), timeout=15)
            if r_check.status_code == 200:
                sha = r_check.json().get("sha")

            payload = {
                "message": mensaje_commit,
                "content": base64.b64encode(contenido_str.encode("utf-8")).decode("utf-8"),
            }
            if sha:
                payload["sha"] = sha

            r = requests.put(_url_github(archivo), headers=_headers_github(), json=payload, timeout=15)
            if r.status_code in (200, 201):
                st.session_state[sha_key] = r.json()["content"]["sha"]
                st.session_state[guardadas_key] = set(datos_set)
                return True, f"{archivo} guardado en GitHub."
            else:
                return False, f"Error al guardar {archivo} en GitHub ({r.status_code}): {r.text}"
        except Exception as e:
            return False, f"Error de conexión con GitHub ({archivo}): {e}"

    st.session_state[guardadas_key] = set(datos_set)
    return True, f"{archivo} guardado localmente."


if "vistas" not in st.session_state:
    vistas_iniciales = cargar_lista_json(ARCHIVO_VISTAS, "vistas_sha")
    st.session_state["vistas"] = set(vistas_iniciales)
    st.session_state["vistas_guardadas"] = set(vistas_iniciales)

if "quiero_ver" not in st.session_state:
    qv_iniciales = cargar_lista_json(ARCHIVO_QUIERO_VER, "quiero_ver_sha")
    st.session_state["quiero_ver"] = set(qv_iniciales)
    st.session_state["quiero_ver_guardadas"] = set(qv_iniciales)


@st.cache_data
def cargar_datos():
    df = pd.read_excel(EXCEL_PATH, sheet_name=HOJA)
    df["Anio"] = pd.to_numeric(df["Anio"], errors="coerce").fillna(0).astype(int)
    df["Puntaje_IMDb"] = pd.to_numeric(df["Puntaje_IMDb"], errors="coerce").fillna(0.0)
    df["Puntaje_Ponderado"] = pd.to_numeric(df["Puntaje_Ponderado"], errors="coerce").fillna(0.0)
    df["Cantidad_Votos"] = pd.to_numeric(df["Cantidad_Votos"], errors="coerce").fillna(0).astype(int)
    df["Generos"] = df["Generos"].fillna("")
    df["Pais_Origen"] = df["Pais_Origen"].fillna("")
    df["Director"] = df["Director"].fillna("")
    df["Actores"] = df["Actores"].fillna("")
    df["Sinopsis"] = df["Sinopsis"].fillna("Sin sinopsis.")
    df["Premios"] = df["Premios"].fillna("")
    df["Rotten_Tomatoes"] = df["Rotten_Tomatoes"].fillna("")
    df["Metascore"] = df["Metascore"].fillna("")
    if "URL_Poster" in df.columns:
        df["URL_Poster"] = df["URL_Poster"].fillna("")
    else:
        df["URL_Poster"] = ""
    return df


@st.cache_data(show_spinner=False)
def cargar_poster_liviano(ruta_poster):
    with Image.open(ruta_poster) as img:
        img = img.convert("RGB")
        img.thumbnail((400, 600))
        return img.copy()


def formatear_valor(val):
    texto = str(val).strip()
    if not texto or texto.lower() in ("nan", "n/a", "none"):
        return "-"
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto


def ir_a_pagina(num_pagina):
    st.session_state["pagina_actual"] = num_pagina


df = cargar_datos()

generos_unicos = sorted({
    g.strip()
    for val in df["Generos"].dropna()
    for g in str(val).split(",")
    if g.strip() and g.strip() != r"\N"
})

paises_unicos = sorted({
    p.strip()
    for val in df["Pais_Origen"].dropna()
    for p in str(val).split(",")
    if p.strip() and p.strip().lower() != "n/a"
})

# --- BARRA LATERAL DE FILTROS ---
st.sidebar.title("Filtros")

if GITHUB_TOKEN:
    st.sidebar.caption("🟢 Sincronizado con GitHub")
else:
    st.sidebar.caption("🟡 Modo local (sin token GitHub)")

# --- BOTONES DE GUARDADO Y RECARGA ---
cambios_vistas = len(st.session_state["vistas"] ^ st.session_state["vistas_guardadas"])
cambios_qv = len(st.session_state["quiero_ver"] ^ st.session_state["quiero_ver_guardadas"])
cambios_totales = cambios_vistas + cambios_qv

if cambios_totales > 0:
    st.sidebar.warning(f"Tenés **{cambios_totales}** cambio(s) sin guardar.")

col_btn1, col_btn2 = st.sidebar.columns(2)
with col_btn1:
    if st.button(
        "💾 Guardar",
        type="primary" if cambios_totales > 0 else "secondary",
        width="stretch",
        help="Guarda tus listas de vistas y 'quiero ver' en GitHub y en tu PC.",
    ):
        errores = []
        with st.spinner("Guardando..."):
            if cambios_vistas > 0 or not os.path.exists(ARCHIVO_VISTAS):
                ok_v, msg_v = guardar_lista_json(
                    ARCHIVO_VISTAS, "vistas_sha", "vistas_guardadas",
                    st.session_state["vistas"], "Actualizar peliculas vistas"
                )
                if not ok_v:
                    errores.append(msg_v)
            if cambios_qv > 0 or not os.path.exists(ARCHIVO_QUIERO_VER):
                ok_q, msg_q = guardar_lista_json(
                    ARCHIVO_QUIERO_VER, "quiero_ver_sha", "quiero_ver_guardadas",
                    st.session_state["quiero_ver"], "Actualizar lista quiero ver"
                )
                if not ok_q:
                    errores.append(msg_q)
        if errores:
            for err in errores:
                st.sidebar.error(err)
        else:
            st.sidebar.success("Listas guardadas correctamente.")

with col_btn2:
    if st.button(
        "🔄 Recargar",
        width="stretch",
        help="Vuelve a leer vistas.json y quiero_ver.json desde GitHub.",
    ):
        vistas_act = cargar_lista_json(ARCHIVO_VISTAS, "vistas_sha")
        st.session_state["vistas"] = set(vistas_act)
        st.session_state["vistas_guardadas"] = set(vistas_act)

        qv_act = cargar_lista_json(ARCHIVO_QUIERO_VER, "quiero_ver_sha")
        st.session_state["quiero_ver"] = set(qv_act)
        st.session_state["quiero_ver_guardadas"] = set(qv_act)
        st.rerun()

st.sidebar.divider()

busqueda = st.sidebar.text_input("Buscar (Título, Director o Actor)").strip().lower()

opcion_vistas = st.sidebar.radio(
    "Películas vistas",
    ["Todas", "Solo no vistas", "Solo vistas"],
    index=0,
)

opcion_qv = st.sidebar.radio(
    "Lista 'Quiero ver'",
    ["Todas", "Solo quiero ver", "Excluir quiero ver"],
    index=0,
)

st.sidebar.subheader("Géneros")
modo_generos = st.sidebar.radio(
    "Condición para incluir",
    ["Y (todos)", "O (cualquiera)"],
    horizontal=True,
)

generos_incluir = []
generos_excluir = []

with st.sidebar.expander("Incluir géneros", expanded=False):
    cols_inc = st.columns(2)
    for idx, g in enumerate(generos_unicos):
        if cols_inc[idx % 2].checkbox(g, key=f"inc_{g}"):
            generos_incluir.append(g)

with st.sidebar.expander("Excluir géneros (NO)", expanded=False):
    cols_exc = st.columns(2)
    for idx, g in enumerate(generos_unicos):
        if cols_exc[idx % 2].checkbox(g, key=f"exc_{g}"):
            generos_excluir.append(g)

paises_sel = st.sidebar.multiselect("País", paises_unicos)

anio_min_data = int(df[df["Anio"] > 0]["Anio"].min())
anio_max_data = int(df["Anio"].max())
rango_anios = st.sidebar.slider("Año", anio_min_data, anio_max_data, (anio_min_data, anio_max_data))

rango_imdb = st.sidebar.slider("Puntaje IMDb (mín - máx)", 0.0, 10.0, (0.0, 10.0), 0.1)
rango_pond = st.sidebar.slider("Puntaje Ponderado (mín - máx)", 0.0, 10.0, (0.0, 10.0), 0.1)

votos_min_data = int(df["Cantidad_Votos"].min())
votos_max_data = int(df["Cantidad_Votos"].max())
rango_votos = st.sidebar.slider(
    "Cantidad de votos (mín - máx)",
    votos_min_data,
    votos_max_data,
    (votos_min_data, votos_max_data),
    step=1000,
)

st.sidebar.subheader("Ordenar por")
mapa_orden = {
    "Puntaje Ponderado": "Puntaje_Ponderado",
    "Puntaje IMDb": "Puntaje_IMDb",
    "Cantidad de Votos": "Cantidad_Votos",
    "Año": "Anio",
    "Título": "Titulo_Principal",
}
criterio_orden = st.sidebar.selectbox("Criterio", list(mapa_orden.keys()))
direccion_orden = st.sidebar.radio("Dirección", ["Descendente", "Ascendente"], horizontal=True)

# --- APLICAR FILTROS ---
filtrado = df.copy()

if busqueda:
    mask = (
        filtrado["Titulo_Principal"].astype(str).str.lower().str.contains(busqueda, na=False)
        | filtrado["Titulo_Original"].astype(str).str.lower().str.contains(busqueda, na=False)
        | filtrado["Titulo_Localizado"].astype(str).str.lower().str.contains(busqueda, na=False)
        | filtrado["Director"].astype(str).str.lower().str.contains(busqueda, na=False)
        | filtrado["Actores"].astype(str).str.lower().str.contains(busqueda, na=False)
    )
    filtrado = filtrado[mask]

if opcion_vistas == "Solo no vistas":
    filtrado = filtrado[~filtrado["ID_IMDb"].astype(str).str.strip().isin(st.session_state["vistas"])]
elif opcion_vistas == "Solo vistas":
    filtrado = filtrado[filtrado["ID_IMDb"].astype(str).str.strip().isin(st.session_state["vistas"])]

if opcion_qv == "Solo quiero ver":
    filtrado = filtrado[filtrado["ID_IMDb"].astype(str).str.strip().isin(st.session_state["quiero_ver"])]
elif opcion_qv == "Excluir quiero ver":
    filtrado = filtrado[~filtrado["ID_IMDb"].astype(str).str.strip().isin(st.session_state["quiero_ver"])]

if generos_incluir or generos_excluir:
    def cumple_generos(texto_generos):
        set_g = {g.strip() for g in str(texto_generos).split(",") if g.strip()}
        if generos_incluir:
            if modo_generos == "Y (todos)":
                if not all(g in set_g for g in generos_incluir):
                    return False
            else:
                if not any(g in set_g for g in generos_incluir):
                    return False
        if generos_excluir:
            if any(g in set_g for g in generos_excluir):
                return False
        return True

    filtrado = filtrado[filtrado["Generos"].apply(cumple_generos)]

if paises_sel:
    mask_pais = filtrado["Pais_Origen"].apply(
        lambda val: any(p.strip() in paises_sel for p in str(val).split(","))
    )
    filtrado = filtrado[mask_pais]

filtrado = filtrado[
    (filtrado["Anio"] >= rango_anios[0])
    & (filtrado["Anio"] <= rango_anios[1])
    & (filtrado["Puntaje_IMDb"] >= rango_imdb[0])
    & (filtrado["Puntaje_IMDb"] <= rango_imdb[1])
    & (filtrado["Puntaje_Ponderado"] >= rango_pond[0])
    & (filtrado["Puntaje_Ponderado"] <= rango_pond[1])
    & (filtrado["Cantidad_Votos"] >= rango_votos[0])
    & (filtrado["Cantidad_Votos"] <= rango_votos[1])
]

col_orden = mapa_orden[criterio_orden]
es_ascendente = direccion_orden == "Ascendente"
filtrado = filtrado.sort_values(by=col_orden, ascending=es_ascendente)

# --- ENCABEZADO Y PAGINACIÓN SUPERIOR ---
st.title("🎬 Mi Catálogo de Películas")
total_filtradas = len(filtrado)
st.caption(
    f"Mostrando **{total_filtradas}** películas de {len(df)} en total · "
    f"Vistas: **{len(st.session_state['vistas'])}** · "
    f"Quiero ver: **{len(st.session_state['quiero_ver'])}**"
)

if total_filtradas == 0:
    st.warning("No hay películas que coincidan con esos filtros.")
    st.stop()

total_paginas = math.ceil(total_filtradas / ITEMS_POR_PAGINA)

if "pagina_actual" not in st.session_state:
    st.session_state["pagina_actual"] = 1
if st.session_state["pagina_actual"] > total_paginas:
    st.session_state["pagina_actual"] = total_paginas
if st.session_state["pagina_actual"] < 1:
    st.session_state["pagina_actual"] = 1

col_pag1, col_pag2 = st.columns([1, 4])
with col_pag1:
    pagina = st.number_input(
        "Página",
        min_value=1,
        max_value=total_paginas,
        step=1,
        key="pagina_actual",
    )
with col_pag2:
    st.write(f"de **{total_paginas}** páginas ({ITEMS_POR_PAGINA} por página)")

inicio = (pagina - 1) * ITEMS_POR_PAGINA
fin = inicio + ITEMS_POR_PAGINA
lote = filtrado.iloc[inicio:fin]

# --- GRILLA / MOSAICO DE 5 COLUMNAS ---
NUM_COLS = 5
cols = st.columns(NUM_COLS)

for i, (_, row) in enumerate(lote.iterrows()):
    col = cols[i % NUM_COLS]
    imdb_id = str(row["ID_IMDb"]).strip()
    ruta_poster = os.path.join(CARPETA_POSTERS, f"{imdb_id}.jpg")
    url_poster = str(row["URL_Poster"]).strip()
    rt_val = formatear_valor(row["Rotten_Tomatoes"])
    meta_val = formatear_valor(row["Metascore"])
    pais_val = formatear_valor(row["Pais_Origen"])

    with col:
        if os.path.exists(ruta_poster):
            try:
                img_liviana = cargar_poster_liviano(ruta_poster)
                st.image(img_liviana, width="stretch")
            except Exception:
                st.info("Error al leer póster")
        elif url_poster.startswith("http"):
            st.image(url_poster, width="stretch")
        else:
            st.info("Sin póster")

        st.markdown(f"**{row['Titulo_Principal']}** ({row['Anio']})")
        st.caption(
            f"⭐ IMDb: {row['Puntaje_IMDb']} | ⚖️ Pond: {row['Puntaje_Ponderado']}  \n"
            f"🍅 RT: {rt_val} | 🟩 Meta: {meta_val}"
        )

        c_v, c_q = st.columns(2)
        with c_v:
            ya_vista = imdb_id in st.session_state["vistas"]
            marcar_vista = st.checkbox("Vista", value=ya_vista, key=f"vista_{imdb_id}")
            if marcar_vista != ya_vista:
                if marcar_vista:
                    st.session_state["vistas"].add(imdb_id)
                else:
                    st.session_state["vistas"].discard(imdb_id)
                st.rerun()
        with c_q:
            ya_qv = imdb_id in st.session_state["quiero_ver"]
            marcar_qv = st.checkbox("Quiero ver", value=ya_qv, key=f"qv_{imdb_id}")
            if marcar_qv != ya_qv:
                if marcar_qv:
                    st.session_state["quiero_ver"].add(imdb_id)
                else:
                    st.session_state["quiero_ver"].discard(imdb_id)
                st.rerun()

        with st.expander("Ver detalles"):
            st.write(f"**País:** {pais_val}")
            st.write(f"**Géneros:** {row['Generos']}")
            st.write(
                f"**Duración:** {int(row['Duracion_Min']) if pd.notna(row['Duracion_Min']) else '?'} min"
            )
            st.write(f"**Director:** {row['Director']}")
            st.write(f"**Actores:** {row['Actores']}")
            st.write(f"**Votos:** {row['Cantidad_Votos']:,}")
            st.write(f"**RT:** {rt_val} | **Metascore:** {meta_val}")
            if row["Premios"]:
                st.write(f"**Premios:** {row['Premios']}")
            st.write(row["Sinopsis"])
            st.markdown(f"[Abrir en IMDb]({row['URL_IMDb']})")

# --- PAGINACIÓN INFERIOR ---
st.divider()
col_prev, col_info, col_next = st.columns([1, 2, 1])

with col_prev:
    st.button(
        "⬅️ Página anterior",
        disabled=(pagina <= 1),
        on_click=ir_a_pagina,
        args=(pagina - 1,),
        width="stretch",
    )

with col_info:
    st.markdown(
        f"<p style='text-align: center; padding-top: 8px;'>Página <b>{pagina}</b> de <b>{total_paginas}</b></p>",
        unsafe_allow_html=True,
    )

with col_next:
    st.button(
        "Siguiente página ➡️",
        disabled=(pagina >= total_paginas),
        on_click=ir_a_pagina,
        args=(pagina + 1,),
        width="stretch",
    )
