"""
app.py
======
Entry point aplikasi Streamlit DSS Penjadwalan Produksi Cigem Creative.

Alur aplikasi:
  1. Sidebar  : konfigurasi (tanggal mulai, resource, setup time)
  2. Upload   : file CSV/Excel pesanan
  3. Validasi : tampilkan error/warning, beri opsi drop atau stop
  4. Optimasi : SA + MILP + FCFS berjalan paralel dengan progress bar
  5. Dashboard: 8 tab hasil
"""

import streamlit as st
import pandas as pd
from datetime import date, timedelta

# Path setup agar import relatif bekerja di Streamlit Cloud
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from config import (
    STASIUN, RESOURCE_CONFIG, BOBOT_PRIORITAS,
    SA_CONFIG, MILP_CONFIG, SETUP_TIME_DEFAULT,
)
from data_handler import baca_file, validasi_dan_bersihkan, ringkasan_pesanan, generate_template
from routing import bangun_routing_semua
from scheduler.simulator import ringkasan_performa
from scheduler.sa_optimizer import jalankan_sa
from scheduler.milp_optimizer import jalankan_milp
from scheduler.benchmark import jalankan_fcfs
from ui.dashboard import render_dashboard


# ---------------------------------------------------------------------------
# KONFIGURASI HALAMAN
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="DSS Penjadwalan Produksi — Cigem Creative",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# SIDEBAR: KONFIGURASI
# ---------------------------------------------------------------------------

def render_sidebar() -> tuple[date, dict, dict]:
    """
    Render sidebar konfigurasi.
    Return (tanggal_mulai, resource_override, setup_time)
    """
    st.sidebar.title("⚙️ Konfigurasi")

    # --- Tanggal mulai produksi ---
    st.sidebar.subheader("Tanggal Produksi")
    tanggal_mulai = st.sidebar.date_input(
        "Tanggal mulai produksi",
        value=date.today(),
        help="Hari pertama produksi batch ini dimulai (t=0).",
    )
    # Skip Minggu
    while tanggal_mulai.weekday() == 6:
        tanggal_mulai += timedelta(days=1)
        st.sidebar.warning("Tanggal digeser ke Senin karena Minggu libur.")

    # --- Resource per stasiun ---
    st.sidebar.subheader("Jumlah Resource per Stasiun")
    st.sidebar.caption("Ubah dari default jika ada kondisi khusus hari ini.")

    resource_override = {}
    for st_id, nama in STASIUN.items():
        default = RESOURCE_CONFIG[st_id]["default"]
        maks    = RESOURCE_CONFIG[st_id]["max"]
        val = st.sidebar.number_input(
            f"St.{st_id} – {nama}",
            min_value=1,
            max_value=maks,
            value=default,
            step=1,
            key=f"resource_{st_id}",
            help=f"Default: {default}, Maks: {maks}",
        )
        if val != default:
            resource_override[st_id] = val

    # --- Setup time ---
    st.sidebar.subheader("Setup Time (menit/job/stasiun)")
    with st.sidebar.expander("Konfigurasi setup time", expanded=False):
        st.caption(
            "Waktu persiapan per job per stasiun. Default 0 karena "
            "kapasitas sudah memperhitungkan setup."
        )
        setup_time = {}
        for st_id, nama in STASIUN.items():
            val = st.sidebar.number_input(
                f"St.{st_id} – {nama}",
                min_value=0.0,
                max_value=60.0,
                value=float(SETUP_TIME_DEFAULT[st_id]),
                step=1.0,
                key=f"setup_{st_id}",
            )
            setup_time[st_id] = val

    return tanggal_mulai, resource_override, setup_time


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main():
    # Header
    st.title("🏭 DSS Penjadwalan Produksi Job Shop")
    st.caption("Cigem Creative — Sistem Pendukung Keputusan Optimasi Jadwal Produksi")

    tanggal_mulai, resource_override, setup_time = render_sidebar()

    # ------------------------------------------------------------------ #
    # STEP 1: UPLOAD FILE
    # ------------------------------------------------------------------ #
    st.header("1. Upload Data Pesanan")

    col_upload, col_template = st.columns([3, 1])
    with col_upload:
        uploaded_file = st.file_uploader(
            "Upload file CSV atau Excel (.csv / .xlsx / .xls)",
            type=["csv", "xlsx", "xls"],
            help="File harus memiliki kolom sesuai template.",
        )
    with col_template:
        st.markdown("**Download template:**")
        template_df = generate_template()
        template_csv = template_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "⬇ Template CSV",
            data=template_csv,
            file_name="template_pesanan.csv",
            mime="text/csv",
        )

    if uploaded_file is None:
        st.info("Upload file data pesanan untuk memulai.", icon="📂")
        _tampilkan_panduan()
        return

    # ------------------------------------------------------------------ #
    # STEP 2: BACA & VALIDASI
    # ------------------------------------------------------------------ #
    df_raw, error_baca = baca_file(uploaded_file)
    if df_raw is None:
        st.error(f"❌ Gagal membaca file: {error_baca}")
        return

    st.success(f"✓ File berhasil dibaca: {len(df_raw)} baris data.")

    # Opsi handling error
    drop_error = st.radio(
        "Jika ada data bermasalah:",
        ["Hentikan proses dan tampilkan semua error",
         "Abaikan baris bermasalah dan lanjutkan"],
        index=0,
        horizontal=True,
    ) == "Abaikan baris bermasalah dan lanjutkan"

    pesanan_valid, error_list = validasi_dan_bersihkan(df_raw, tanggal_mulai, drop_error)

    # Tampilkan error
    if error_list:
        with st.expander(f"⚠ {len(error_list)} baris bermasalah — klik untuk detail", expanded=True):
            st.dataframe(pd.DataFrame(error_list), use_container_width=True, hide_index=True)
        if not drop_error:
            st.error("Proses dihentikan. Perbaiki data lalu upload ulang, atau pilih 'Abaikan baris bermasalah'.")
            return

    if not pesanan_valid:
        st.error("Tidak ada pesanan valid untuk dijadwalkan.")
        return

    st.success(f"✓ {len(pesanan_valid)} pesanan valid siap dijadwalkan.")

    # Preview data
    with st.expander("Preview data pesanan", expanded=False):
        st.dataframe(ringkasan_pesanan(pesanan_valid), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------ #
    # STEP 3: BANGUN ROUTING
    # ------------------------------------------------------------------ #
    pesanan_routed = bangun_routing_semua(pesanan_valid)

    # ------------------------------------------------------------------ #
    # STEP 4: OPTIMASI
    # ------------------------------------------------------------------ #
    st.header("2. Jalankan Optimasi")

    if st.button("🚀 Mulai Optimasi", type="primary", use_container_width=True):
        _jalankan_optimasi_dan_render(
            pesanan_routed, tanggal_mulai, resource_override, setup_time
        )


def _jalankan_optimasi_dan_render(pesanan_routed, tanggal_mulai, resource_override, setup_time):
    """Jalankan ketiga metode dan render dashboard."""

    progress_bar = st.progress(0, text="Memulai optimasi...")
    status_text  = st.empty()

    # -- FCFS (cepat, tidak perlu progress) --
    status_text.text("Menjalankan benchmark FCFS...")
    hasil_fcfs, fcfs_wt, _ = jalankan_fcfs(
        pesanan_routed,
        resource_override=resource_override if resource_override else None,
        setup_time=setup_time,
    )
    progress_bar.progress(15, text="FCFS selesai...")

    # -- SA --
    status_text.text("Menjalankan Simulated Annealing (8.000 iterasi)...")

    def sa_callback(iterasi, suhu, best_wt):
        pct = 15 + int((iterasi / SA_CONFIG["n_iterasi"]) * 50)
        progress_bar.progress(
            min(pct, 65),
            text=f"SA iterasi {iterasi:,}/{SA_CONFIG['n_iterasi']:,} — Best WTard: {best_wt:.1f}",
        )

    hasil_sa, sa_wt, info_sa = jalankan_sa(
        pesanan_routed,
        resource_override=resource_override if resource_override else None,
        setup_time=setup_time,
        callback_progress=sa_callback,
    )
    progress_bar.progress(65, text="SA selesai, menjalankan MILP...")

    # -- MILP (dengan warm start dari SA) --
    status_text.text(f"Menjalankan MILP (batas waktu {MILP_CONFIG['time_limit_detik']} detik)...")
    sa_urutan = info_sa.get("urutan_terbaik", [])
    hasil_milp, milp_wt, info_milp = jalankan_milp(
        pesanan_routed,
        sa_urutan=sa_urutan,
        resource_override=resource_override if resource_override else None,
        setup_time=setup_time,
    )
    progress_bar.progress(95, text="Menentukan jadwal terbaik...")

    # -- Pilih pemenang --
    kandidat = {"SA": (hasil_sa, sa_wt)}
    if hasil_milp is not None and milp_wt is not None:
        kandidat["MILP"] = (hasil_milp, milp_wt)

    nama_pemenang = min(kandidat, key=lambda k: kandidat[k][1])
    hasil_pemenang, _ = kandidat[nama_pemenang]

    progress_bar.progress(100, text="✓ Optimasi selesai!")
    status_text.empty()

    # -- Summary banner --
    perf_pemenang = ringkasan_performa(hasil_pemenang)
    perf_fcfs     = ringkasan_performa(hasil_fcfs)

    col1, col2, col3 = st.columns(3)
    col1.metric(
        "Metode Terbaik",
        nama_pemenang,
        f"W.Tardiness: {perf_pemenang['total_weighted_tardiness']:,.1f}",
    )
    col2.metric(
        "Tepat Waktu",
        f"{perf_pemenang['n_tepat_waktu']}/{perf_pemenang['n_job']}",
        f"{perf_pemenang['pct_tepat_waktu']}%",
    )
    if perf_fcfs["total_weighted_tardiness"] > 0:
        improvement = (
            (perf_fcfs["total_weighted_tardiness"] - perf_pemenang["total_weighted_tardiness"])
            / perf_fcfs["total_weighted_tardiness"] * 100
        )
        col3.metric(
            "Improvement vs FCFS",
            f"{improvement:.1f}%",
            "pengurangan weighted tardiness",
        )
    else:
        col3.metric("FCFS Baseline", "Zero tardiness", "Semua tepat waktu")

    st.divider()

    # -- Dashboard 8 tab --
    st.header("3. Hasil Optimasi")
    render_dashboard(
        hasil_pemenang=hasil_pemenang,
        hasil_sa=hasil_sa,
        hasil_fcfs=hasil_fcfs,
        pesanan_routed=pesanan_routed,
        tanggal_mulai=tanggal_mulai,
        nama_pemenang=nama_pemenang,
        info_sa=info_sa,
        info_milp=info_milp,
        resource_aktual=resource_override,
        setup_time=setup_time,
    )


# ---------------------------------------------------------------------------
# PANDUAN PENGGUNAAN
# ---------------------------------------------------------------------------

def _tampilkan_panduan():
    with st.expander("📖 Panduan Penggunaan", expanded=True):
        st.markdown("""
        **Langkah penggunaan:**
        1. **Konfigurasi** di sidebar kiri: atur tanggal mulai produksi dan jumlah resource
        2. **Download template** CSV dan isi dengan data pesanan bulan ini
        3. **Upload file** yang sudah diisi
        4. Klik **Mulai Optimasi** dan tunggu hasilnya

        **Format file yang dibutuhkan:**
        | Kolom | Deskripsi | Contoh |
        |-------|-----------|--------|
        | `id_pesanan` | ID unik pesanan | ORD-001 |
        | `jenis_produk` | kaos / polo / kemeja / jaket | kaos |
        | `jumlah_unit` | Jumlah unit pesanan | 100 |
        | `deadline` | Batas waktu (YYYY-MM-DD) | 2024-06-15 |
        | `prioritas` | Normal / Tinggi / Kritis | Normal |
        | `furing` | 0 atau 1 | 0 |
        | `sablon` | 0 atau 1 | 1 |
        | `dtf` | 0 atau 1 | 0 |
        | `bordir` | 0 atau 1 | 0 |
        | `kancing` | 0 atau 1 | 0 |

        **Catatan:** Kaos tidak bisa menggunakan furing atau kancing (otomatis diabaikan).
        """)


# ---------------------------------------------------------------------------
# RUN
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()
