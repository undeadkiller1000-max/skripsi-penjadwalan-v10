"""
ui/dashboard.py
===============
Fungsi render untuk setiap tab dashboard Streamlit (8 tab).

Tab 1 – Gantt Pemenang (2 mode warna)
Tab 2 – Gantt SA
Tab 3 – Gantt FCFS
Tab 4 – Laporan Manajemen
Tab 5 – Lembar Kerja per Stasiun
Tab 6 – Verifikasi & Routing Chart
Tab 7 – Re-optimasi (pesanan baru di tengah produksi)
Tab 8 – Analisis Crashing

Setiap fungsi menerima data yang sudah dihitung dan hanya bertanggung jawab
pada rendering Streamlit — tidak ada logika bisnis di sini.
"""

import streamlit as st
import pandas as pd
from datetime import date

from config import STASIUN, RESOURCE_CONFIG
from features.calendar_utils import menit_ke_tanggal_waktu, format_durasi
from scheduler.verifier import verifikasi_jadwal, buat_routing_chart
from scheduler.simulator import ringkasan_performa
from ui.gantt_chart import buat_gantt
from ui.exporter import export_ke_excel


# ---------------------------------------------------------------------------
# RENDER SEMUA TAB SEKALIGUS
# ---------------------------------------------------------------------------

def render_dashboard(
    hasil_pemenang: list[dict],
    hasil_sa: list[dict],
    hasil_fcfs: list[dict],
    pesanan_routed: list[dict],
    tanggal_mulai: date,
    nama_pemenang: str,
    info_sa: dict,
    info_milp: dict,
    resource_aktual: dict,
    setup_time: dict,
):
    """Entry point utama — render semua 8 tab."""

    tabs = st.tabs([
        f"📊 Gantt {nama_pemenang}",
        "📊 Gantt SA",
        "📊 Gantt FCFS",
        "📋 Laporan Manajemen",
        "🏭 Lembar Kerja Stasiun",
        "✅ Verifikasi & Routing",
        "➕ Pesanan Baru",
        "⚡ Analisis Crashing",
    ])

    with tabs[0]:
        _tab_gantt(hasil_pemenang, tanggal_mulai, f"Jadwal Terbaik ({nama_pemenang})")

    with tabs[1]:
        _tab_gantt(hasil_sa, tanggal_mulai, "Jadwal Simulated Annealing")

    with tabs[2]:
        _tab_gantt(hasil_fcfs, tanggal_mulai, "Jadwal FCFS (Kondisi Saat Ini)")

    with tabs[3]:
        _tab_laporan_manajemen(
            hasil_pemenang, hasil_fcfs, tanggal_mulai,
            nama_pemenang, info_sa, info_milp
        )

    with tabs[4]:
        _tab_lembar_kerja_stasiun(hasil_pemenang, tanggal_mulai)

    with tabs[5]:
        _tab_verifikasi(hasil_pemenang, pesanan_routed, tanggal_mulai)

    with tabs[6]:
        render_tab_reoptimasi(
            hasil_pemenang, pesanan_routed, tanggal_mulai,
            resource_aktual or {}, setup_time or {}
        )

    with tabs[7]:
        render_tab_crashing(pesanan_routed, tanggal_mulai, setup_time or {})

    # Tombol download di bawah semua tab
    st.divider()
    _render_download(hasil_pemenang, hasil_fcfs, tanggal_mulai, nama_pemenang)


# ---------------------------------------------------------------------------
# TAB 1-3: GANTT
# ---------------------------------------------------------------------------

def _tab_gantt(hasil_list, tanggal_mulai, judul):
    if not hasil_list:
        st.warning("Tidak ada data jadwal untuk ditampilkan.")
        return

    performa = ringkasan_performa(hasil_list)

    # Metrik ringkasan
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total W.Tardiness", f"{performa['total_weighted_tardiness']:,.1f}")
    col2.metric("Tepat Waktu",
                f"{performa['n_tepat_waktu']}/{performa['n_job']}",
                f"{performa['pct_tepat_waktu']}%")
    col3.metric("Maks Tardiness", format_durasi(performa['maks_tardiness']))
    col4.metric("Rata-rata Tardiness", format_durasi(performa['rata_tardiness']))

    st.divider()

    mode = st.radio(
        "Mode warna:",
        ["Per pesanan", "Status ketepatan waktu"],
        horizontal=True,
        key=f"mode_{judul}",
    )
    mode_key = "job" if mode == "Per pesanan" else "status"

    fig = buat_gantt(hasil_list, tanggal_mulai, mode=mode_key, judul=judul)
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Lihat data tabel"):
        rows = []
        for h in hasil_list:
            tgl_s, wkt_s = menit_ke_tanggal_waktu(tanggal_mulai, h["completion_time"])
            rows.append({
                "ID": h["id_pesanan"],
                "Produk": h["jenis_produk"].capitalize(),
                "Unit": h["jumlah_unit"],
                "Prioritas": h["prioritas"],
                "Selesai": f"{tgl_s.strftime('%d/%m/%Y')} {wkt_s}",
                "Deadline": h["deadline_tgl"].strftime("%d/%m/%Y"),
                "Tardiness": format_durasi(h["tardiness"]),
                "Status": "⚠ Terlambat" if h["terlambat"] else "✓ Tepat",
            })
        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# TAB 4: LAPORAN MANAJEMEN
# ---------------------------------------------------------------------------

def _tab_laporan_manajemen(hasil_pemenang, hasil_fcfs, tanggal_mulai,
                            nama_pemenang, info_sa, info_milp):
    st.subheader("Perbandingan Performa Metode")

    perf_pemenang = ringkasan_performa(hasil_pemenang)
    perf_fcfs     = ringkasan_performa(hasil_fcfs)

    # Tabel perbandingan metode
    data_perbandingan = {
        "Metode": [nama_pemenang, "FCFS"],
        "Total W.Tardiness": [
            perf_pemenang["total_weighted_tardiness"],
            perf_fcfs["total_weighted_tardiness"],
        ],
        "Tepat Waktu": [
            f"{perf_pemenang['n_tepat_waktu']}/{perf_pemenang['n_job']}",
            f"{perf_fcfs['n_tepat_waktu']}/{perf_fcfs['n_job']}",
        ],
        "% Tepat Waktu": [
            f"{perf_pemenang['pct_tepat_waktu']}%",
            f"{perf_fcfs['pct_tepat_waktu']}%",
        ],
        "Maks Tardiness": [
            format_durasi(perf_pemenang["maks_tardiness"]),
            format_durasi(perf_fcfs["maks_tardiness"]),
        ],
    }
    st.dataframe(pd.DataFrame(data_perbandingan), use_container_width=True, hide_index=True)

    # Improvement
    if perf_fcfs["total_weighted_tardiness"] > 0:
        improvement = (
            (perf_fcfs["total_weighted_tardiness"] - perf_pemenang["total_weighted_tardiness"])
            / perf_fcfs["total_weighted_tardiness"] * 100
        )
        delta_color = "normal" if improvement >= 0 else "inverse"
        st.metric(
            label=f"Improvement {nama_pemenang} vs FCFS",
            value=f"{improvement:.1f}%",
            delta=f"Pengurangan W.Tardiness sebesar {improvement:.1f}%",
        )
    else:
        st.info("FCFS sudah menghasilkan zero tardiness — tidak ada ruang untuk improvement.")

    st.divider()

    # Info komputasi
    st.subheader("Info Komputasi")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Simulated Annealing**")
        if info_sa:
            st.write(f"- Iterasi: {info_sa.get('n_iterasi_dijalankan', '-'):,}")
            st.write(f"- Waktu: {info_sa.get('waktu_komputasi_detik', '-')} detik")
            st.write(f"- W.Tardiness SA: {info_sa.get('wt_terbaik', '-'):.1f}")
    with col2:
        st.markdown("**MILP (CBC)**")
        if info_milp:
            st.write(f"- Status: {info_milp.get('status', '-')}")
            st.write(f"- Waktu: {info_milp.get('waktu_komputasi_detik', '-')} detik")
            wt_milp = info_milp.get('objective_value')
            st.write(f"- W.Tardiness MILP: {wt_milp:.1f}" if wt_milp else "- MILP: tidak ada solusi")

    st.divider()

    # Detail per pesanan
    st.subheader(f"Detail Jadwal — {nama_pemenang}")
    rows = []
    for h in hasil_pemenang:
        tgl_s, wkt_s = menit_ke_tanggal_waktu(tanggal_mulai, h["completion_time"])
        rows.append({
            "ID Pesanan":     h["id_pesanan"],
            "Produk":         h["jenis_produk"].capitalize(),
            "Unit":           h["jumlah_unit"],
            "Prioritas":      h["prioritas"],
            "Deadline":       h["deadline_tgl"].strftime("%d/%m/%Y"),
            "Estimasi Selesai": f"{tgl_s.strftime('%d/%m/%Y')} {wkt_s}",
            "Tardiness":      format_durasi(h["tardiness"]),
            "W.Tardiness":    f"{h['weighted_tardiness']:.1f}",
            "Status":         "⚠ Terlambat" if h["terlambat"] else "✓ Tepat Waktu",
        })
    df = pd.DataFrame(rows)
    st.dataframe(
        df.style.apply(
            lambda row: ["background-color: #FDECEA" if row["Status"].startswith("⚠")
                         else "background-color: #EAF7EC"] * len(row),
            axis=1
        ),
        use_container_width=True, hide_index=True,
    )


# ---------------------------------------------------------------------------
# TAB 5: LEMBAR KERJA PER STASIUN
# ---------------------------------------------------------------------------

def _tab_lembar_kerja_stasiun(hasil_list, tanggal_mulai):
    st.subheader("Lembar Kerja Operasional per Stasiun")
    st.caption("Pilih stasiun untuk melihat jadwal harian operator/tim di stasiun tersebut.")

    stasiun_aktif = sorted({
        st for h in hasil_list for st in h["schedule"].keys()
    })

    if not stasiun_aktif:
        st.warning("Tidak ada data.")
        return

    pilihan = st.selectbox(
        "Pilih stasiun:",
        options=stasiun_aktif,
        format_func=lambda st: f"St.{st} – {STASIUN[st]}",
        key="stasiun_lembar_kerja",
    )

    # Kumpulkan operasi di stasiun terpilih
    ops_list = []
    for h in hasil_list:
        if pilihan in h["schedule"]:
            ops = h["schedule"][pilihan]
            tgl_m, wkt_m = menit_ke_tanggal_waktu(tanggal_mulai, ops["start"])
            tgl_s, wkt_s = menit_ke_tanggal_waktu(tanggal_mulai, ops["end"])
            ops_list.append({
                "Resource #":     ops["resource"],
                "ID Pesanan":     h["id_pesanan"],
                "Produk":         h["jenis_produk"].capitalize(),
                "Unit":           h["jumlah_unit"],
                "Prioritas":      h["prioritas"],
                "Tgl Mulai":      tgl_m.strftime("%d/%m/%Y"),
                "Jam Mulai":      wkt_m,
                "Tgl Selesai":    tgl_s.strftime("%d/%m/%Y"),
                "Jam Selesai":    wkt_s,
                "Durasi":         format_durasi(ops["end"] - ops["start"]),
                "Status":         "⚠ Terlambat" if h["terlambat"] else "✓ Tepat",
                "_start_mnt":     ops["start"],
            })

    ops_list.sort(key=lambda x: (x["Resource #"], x["_start_mnt"]))

    # Hapus kolom internal
    df = pd.DataFrame(ops_list).drop(columns=["_start_mnt"])
    st.dataframe(
        df.style.apply(
            lambda row: ["background-color: #FDECEA" if row["Status"].startswith("⚠")
                         else "background-color: #EAF7EC"] * len(row),
            axis=1
        ),
        use_container_width=True, hide_index=True,
    )
    st.caption(f"Total {len(ops_list)} operasi di stasiun ini.")


# ---------------------------------------------------------------------------
# TAB 6: VERIFIKASI & ROUTING CHART
# ---------------------------------------------------------------------------

def _tab_verifikasi(hasil_pemenang, pesanan_routed, tanggal_mulai):
    st.subheader("Verifikasi Jadwal")

    laporan = verifikasi_jadwal(hasil_pemenang, tanggal_mulai)

    # Ringkasan
    if laporan["lulus"]:
        st.success(laporan["ringkasan"])
    else:
        st.error(laporan["ringkasan"])

    col1, col2, col3 = st.columns(3)
    _render_cek_item(col1, "No-Overlap Resource", laporan["no_overlap"])
    _render_cek_item(col2, "Urutan Operasi (Precedence)", laporan["precedence"])
    _render_cek_item(col3, "Tidak Ada Operasi di Minggu", laporan["no_sunday"])

    # Detail pelanggaran
    for nama, key in [("No-Overlap", "no_overlap"), ("Precedence", "precedence"), ("No-Sunday", "no_sunday")]:
        pelanggaran = laporan[key]["pelanggaran"]
        if pelanggaran:
            with st.expander(f"Detail pelanggaran {nama} ({len(pelanggaran)})"):
                st.dataframe(pd.DataFrame(pelanggaran), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Operation Process Chart (Routing per Pesanan)")
    chart_data = buat_routing_chart(pesanan_routed)
    st.dataframe(pd.DataFrame(chart_data), use_container_width=True, hide_index=True)


def _render_cek_item(col, label, hasil_cek):
    with col:
        if hasil_cek["lulus"]:
            st.success(f"✓ {label}")
        else:
            n = len(hasil_cek["pelanggaran"])
            st.error(f"✗ {label}\n{n} pelanggaran")


# ---------------------------------------------------------------------------
# TAB 7: RE-OPTIMASI (PLACEHOLDER — diisi di features/reoptimizer.py)
# ---------------------------------------------------------------------------

def _tab_reoptimasi_placeholder():
    st.subheader("Penjadwalan Pesanan Baru di Tengah Produksi")
    st.info(
        "Fitur ini memungkinkan penambahan pesanan baru tanpa mengulang "
        "seluruh proses penjadwalan. Pesanan yang sudah mulai dikerjakan "
        "dapat dikunci posisinya.",
        icon="ℹ️",
    )
    st.caption("Fitur ini tersedia setelah modul re-optimasi selesai dikonfigurasi.")


# ---------------------------------------------------------------------------
# TAB 8: CRASHING (PLACEHOLDER — diisi di features/crashing.py)
# ---------------------------------------------------------------------------

def _tab_crashing_placeholder():
    st.subheader("Analisis Crashing — Penambahan Resource")
    st.info(
        "Analisis ini menghitung berapa resource tambahan yang dibutuhkan "
        "agar seluruh pesanan bisa selesai tepat waktu.",
        icon="ℹ️",
    )
    st.caption("Fitur ini tersedia setelah modul crashing selesai dikonfigurasi.")


# ---------------------------------------------------------------------------
# DOWNLOAD BUTTON
# ---------------------------------------------------------------------------

def _render_download(hasil_pemenang, hasil_fcfs, tanggal_mulai, nama_metode):
    st.subheader("Unduh Hasil")
    col1, col2 = st.columns([2, 1])
    with col1:
        st.caption(
            "File Excel berisi 4 sheet: Laporan Manajemen, Jadwal per Stasiun, "
            f"Detail {nama_metode}, dan Detail FCFS."
        )
    with col2:
        try:
            excel_bytes = export_ke_excel(
                hasil_pemenang, hasil_fcfs, tanggal_mulai, nama_metode
            )
            st.download_button(
                label="⬇ Unduh Excel",
                data=excel_bytes,
                file_name=f"jadwal_cigem_{tanggal_mulai.strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        except Exception as e:
            st.error(f"Gagal membuat file Excel: {e}")


# ---------------------------------------------------------------------------
# TAB 7: RE-OPTIMASI — IMPLEMENTASI PENUH
# ---------------------------------------------------------------------------

def render_tab_reoptimasi(
    hasil_jadwal_aktif: list[dict],
    pesanan_routed: list[dict],
    tanggal_mulai: date,
    resource_override: dict,
    setup_time: dict,
):
    """
    Render tab re-optimasi pesanan baru di tengah produksi.
    Dipanggil dari dashboard.py saat tab 7 aktif.
    """
    from features.reoptimizer import jalankan_reoptimasi
    from data_handler import validasi_dan_bersihkan, generate_template
    from routing import bangun_routing_semua

    st.subheader("Penjadwalan Pesanan Baru di Tengah Produksi")
    st.info(
        "Tandai pesanan yang sudah mulai dikerjakan sebagai 'terkunci', "
        "lalu input pesanan baru. Sistem akan mencari jadwal terbaik "
        "tanpa menggeser pesanan yang sudah berjalan.",
        icon="ℹ️",
    )

    if not hasil_jadwal_aktif:
        st.warning("Belum ada jadwal aktif. Jalankan optimasi utama terlebih dahulu.")
        return

    # -- Pilih pesanan yang terkunci --
    st.markdown("**Langkah 1: Tandai pesanan yang sudah mulai dikerjakan**")
    id_terkunci = []
    cols = st.columns(3)
    for i, h in enumerate(hasil_jadwal_aktif):
        with cols[i % 3]:
            tgl_s, wkt_s = menit_ke_tanggal_waktu(tanggal_mulai, h["completion_time"])
            if st.checkbox(
                f"{h['id_pesanan']} ({h['jenis_produk']} {h['jumlah_unit']}u)",
                key=f"kunci_{h['id_pesanan']}",
                help=f"Estimasi selesai: {tgl_s.strftime('%d/%m')} {wkt_s}",
            ):
                id_terkunci.append(h["id_pesanan"])

    st.caption(f"{len(id_terkunci)} pesanan ditandai terkunci.")

    st.divider()

    # -- Input pesanan baru --
    st.markdown("**Langkah 2: Input pesanan baru**")

    uploaded = st.file_uploader(
        "Upload file pesanan baru (CSV/Excel)",
        type=["csv","xlsx","xls"],
        key="reopt_upload",
    )

    if uploaded is None:
        # Form input manual untuk 1 pesanan baru
        with st.expander("Atau input manual satu pesanan baru"):
            col1, col2, col3 = st.columns(3)
            with col1:
                id_baru   = st.text_input("ID Pesanan", "ORD-NEW-001", key="reopt_id")
                jenis_baru = st.selectbox("Jenis Produk", ["kaos","polo","kemeja","jaket"], key="reopt_jenis")
                unit_baru  = st.number_input("Jumlah Unit", 1, 10000, 100, key="reopt_unit")
            with col2:
                from datetime import timedelta
                dl_baru   = st.date_input("Deadline", value=tanggal_mulai + timedelta(days=14), key="reopt_dl")
                prio_baru = st.selectbox("Prioritas", ["Normal","Tinggi","Kritis"], key="reopt_prio")
                furing_baru = st.checkbox("Furing", key="reopt_furing") if jenis_baru in ("kemeja","jaket") else False
            with col3:
                sablon_baru = st.checkbox("Sablon", key="reopt_sablon")
                dtf_baru    = st.checkbox("DTF", key="reopt_dtf")
                bordir_baru = st.checkbox("Bordir", key="reopt_bordir")
                kancing_baru = st.checkbox("Kancing", key="reopt_kancing") if jenis_baru != "kaos" else False

            if st.button("Jalankan Re-optimasi", type="primary", key="btn_reopt_manual"):
                import pandas as pd_
                df_baru = pd_.DataFrame([{
                    "id_pesanan": id_baru, "jenis_produk": jenis_baru,
                    "jumlah_unit": unit_baru, "deadline": dl_baru.strftime("%Y-%m-%d"),
                    "prioritas": prio_baru, "furing": int(furing_baru),
                    "sablon": int(sablon_baru), "dtf": int(dtf_baru),
                    "bordir": int(bordir_baru), "kancing": int(kancing_baru),
                }])
                _proses_reoptimasi(
                    df_baru, id_terkunci, hasil_jadwal_aktif,
                    pesanan_routed, tanggal_mulai, resource_override, setup_time
                )
        return

    # Jika ada file upload
    from data_handler import baca_file
    df_baru_raw, err = baca_file(uploaded)
    if df_baru_raw is None:
        st.error(f"Gagal baca file: {err}")
        return

    if st.button("Jalankan Re-optimasi", type="primary", key="btn_reopt_file"):
        _proses_reoptimasi(
            df_baru_raw, id_terkunci, hasil_jadwal_aktif,
            pesanan_routed, tanggal_mulai, resource_override, setup_time
        )


def _proses_reoptimasi(
    df_baru, id_terkunci, hasil_jadwal_aktif,
    pesanan_routed, tanggal_mulai, resource_override, setup_time
):
    from features.reoptimizer import jalankan_reoptimasi
    from data_handler import validasi_dan_bersihkan
    from routing import bangun_routing_semua

    pesanan_baru_raw, errors = validasi_dan_bersihkan(df_baru, tanggal_mulai, drop_error=True)
    if errors:
        st.warning(f"{len(errors)} baris error diabaikan.")
    if not pesanan_baru_raw:
        st.error("Tidak ada pesanan baru yang valid.")
        return

    pesanan_baru_routed = bangun_routing_semua(pesanan_baru_raw)

    # Pisah terkunci vs bebas
    pesanan_terkunci = [h for h in hasil_jadwal_aktif if h["id_pesanan"] in set(id_terkunci)]
    pesanan_bebas    = [p for p in pesanan_routed if p["id_pesanan"] not in set(id_terkunci)]

    with st.spinner("Menjalankan re-optimasi..."):
        hasil = jalankan_reoptimasi(
            pesanan_terkunci, pesanan_bebas, pesanan_baru_routed,
            tanggal_mulai, resource_override, setup_time
        )

    st.success(f"Re-optimasi selesai dalam {hasil['waktu_komputasi']}s")

    # Tampilkan hasil pesanan baru
    st.markdown("**Estimasi pesanan baru:**")
    for jid, rek in hasil["rekomendasi_deadline"].items():
        col1, col2, col3 = st.columns(3)
        col1.metric("Estimasi Selesai", f"{rek['estimasi_selesai'].strftime('%d/%m/%Y')} {rek['waktu_selesai']}")
        col2.metric("Deadline Rekomendasi", rek["deadline_rekomendasi"].strftime("%d/%m/%Y"))
        col3.metric("Completion (mnt)", f"{rek['completion_mnt']:.0f}")

    # Dampak ke pesanan lama
    dampak = hasil["dampak"]
    if dampak["n_terdampak"] > 0:
        st.warning(f"⚠ {dampak['n_terdampak']} pesanan lama menjadi terlambat akibat pesanan baru.")
    else:
        st.success("✓ Tidak ada pesanan lama yang terdampak.")

    # Gantt chart jadwal baru
    if hasil["jadwal_lengkap"]:
        from ui.gantt_chart import buat_gantt
        fig = buat_gantt(hasil["jadwal_lengkap"], tanggal_mulai,
                         mode="status", judul="Jadwal Setelah Re-optimasi")
        st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# TAB 8: CRASHING — IMPLEMENTASI PENUH
# ---------------------------------------------------------------------------

def render_tab_crashing(
    pesanan_routed: list[dict],
    tanggal_mulai: date,
    setup_time: dict,
):
    """Render tab analisis crashing."""
    from features.crashing import (
        crashing_target_tanggal, crashing_target_persen, crashing_realita_cigem
    )

    st.subheader("Analisis Crashing — Penambahan Resource")
    st.info(
        "Analisis ini menghitung resource tambahan minimum yang dibutuhkan "
        "agar target ketepatan waktu tercapai.",
        icon="⚡",
    )

    skenario = st.radio(
        "Pilih skenario analisis:",
        ["Skenario 1: Target Tanggal Selesai",
         "Skenario 2: Target Persen Percepatan",
         "Skenario 3: Realita Cigem (Tambah Tim Jahit Kaos/Polo)"],
        key="skenario_crashing",
    )

    if skenario.startswith("Skenario 1"):
        from datetime import timedelta
        col1, col2 = st.columns(2)
        with col1:
            tanggal_target = st.date_input(
                "Target semua pesanan selesai sebelum:",
                value=tanggal_mulai + timedelta(days=30),
                key="crash_tgl_target",
            )
        with col2:
            stasiun_crash = st.multiselect(
                "Stasiun yang boleh ditambah resource:",
                options=list(range(1, 11)),
                default=[2, 3, 8],
                format_func=lambda x: f"St.{x} – {STASIUN[x]}",
                key="crash_st_1",
            )
        if st.button("Jalankan Analisis", type="primary", key="btn_crash_1"):
            with st.spinner("Menganalisis..."):
                hasil = crashing_target_tanggal(
                    pesanan_routed, tanggal_target, tanggal_mulai,
                    stasiun_crash, setup_time
                )
            _render_hasil_crashing(hasil, tanggal_mulai)

    elif skenario.startswith("Skenario 2"):
        col1, col2 = st.columns(2)
        with col1:
            persen = st.slider(
                "Target percepatan weighted tardiness (%):",
                min_value=10, max_value=100, value=50, step=10,
                key="crash_persen",
            )
        with col2:
            stasiun_crash = st.multiselect(
                "Stasiun yang boleh ditambah resource:",
                options=list(range(1, 11)),
                default=[2, 3, 8],
                format_func=lambda x: f"St.{x} – {STASIUN[x]}",
                key="crash_st_2",
            )
        if st.button("Jalankan Analisis", type="primary", key="btn_crash_2"):
            with st.spinner("Menganalisis..."):
                hasil = crashing_target_persen(
                    pesanan_routed, persen, stasiun_crash, setup_time
                )
            _render_hasil_crashing(hasil, tanggal_mulai)

    else:  # Skenario 3
        st.caption(
            "Menguji penambahan tim di St.2 (Jahit Kaos/Polo) dari 1 hingga 3 tim. "
            "Sesuai kondisi riil Cigem Creative."
        )
        if st.button("Jalankan Analisis", type="primary", key="btn_crash_3"):
            with st.spinner("Menganalisis 3 level penambahan tim..."):
                hasil = crashing_realita_cigem(pesanan_routed, setup_time)
            _render_hasil_crashing_cigem(hasil, tanggal_mulai)


def _render_hasil_crashing(hasil: dict, tanggal_mulai: date):
    """Render hasil crashing skenario 1 & 2."""
    st.divider()
    if hasil["tercapai"]:
        st.success(f"✓ Target tercapai! {hasil['label']}")
    else:
        st.warning(f"⚠ Target tidak tercapai meski semua stasiun sudah di kapasitas maks.")

    col1, col2, col3 = st.columns(3)
    col1.metric("WTardiness Awal", f"{hasil['wt_awal']:,.1f}")
    col2.metric("WTardiness Final", f"{hasil['wt_final']:,.1f}",
                delta=f"-{hasil['improvement_pct']}%")
    col3.metric("Tepat Waktu", f"{hasil['pct_tepat_waktu']}%")

    # Tabel langkah crashing
    if hasil["langkah"]:
        st.markdown("**Langkah penambahan resource:**")
        df_langkah = pd.DataFrame(hasil["langkah"])
        st.dataframe(df_langkah, use_container_width=True, hide_index=True)

    # Resource tambahan
    if hasil["resource_tambahan"]:
        st.markdown("**Ringkasan resource yang perlu ditambah:**")
        for st_id, tambah in hasil["resource_tambahan"].items():
            from config import RESOURCE_CONFIG as RC
            default = RC[st_id]["default"]
            st.write(f"- St.{st_id} {STASIUN[st_id]}: +{tambah} "
                     f"(dari {default} → {default+tambah})")
    else:
        st.info("Tidak ada resource tambahan yang diperlukan.")

    # Gantt chart hasil
    if hasil["hasil_final"]:
        from ui.gantt_chart import buat_gantt
        fig = buat_gantt(hasil["hasil_final"], tanggal_mulai,
                         mode="status", judul="Jadwal Setelah Crashing")
        st.plotly_chart(fig, use_container_width=True)


def _render_hasil_crashing_cigem(hasil: dict, tanggal_mulai: date):
    """Render hasil crashing skenario 3 (Cigem)."""
    st.divider()
    rek = hasil["rekomendasi_tim"]
    if rek:
        st.success(f"✓ Zero tardiness tercapai dengan {rek} tim di St.2 (Jahit Kaos/Polo)")
    else:
        st.warning("⚠ Penambahan tim di St.2 saja tidak cukup untuk menghilangkan semua keterlambatan.")

    # Tabel perbandingan level
    rows = []
    for lv in hasil["hasil_per_level"]:
        rows.append({
            "Jumlah Tim St.2": lv["n_tim"],
            "WTardiness":      round(lv["total_wt"], 1),
            "Tepat Waktu":     f"{lv['n_tepat_waktu']}/{lv['n_tepat_waktu']+lv['n_terlambat']}",
            "% Tepat Waktu":   f"{lv['pct_tepat_waktu']}%",
            "Rekomendasi":     "← Minimum" if lv["n_tim"] == rek else "",
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # Gantt chart level yang direkomendasikan atau level terbaik
    level_tampil = rek if rek else hasil["hasil_per_level"][-1]["n_tim"]
    jadwal_tampil = next(
        lv["hasil"] for lv in hasil["hasil_per_level"] if lv["n_tim"] == level_tampil
    )
    from ui.gantt_chart import buat_gantt
    fig = buat_gantt(jadwal_tampil, tanggal_mulai,
                     mode="status",
                     judul=f"Jadwal dengan {level_tampil} Tim Jahit Kaos/Polo")
    st.plotly_chart(fig, use_container_width=True)
