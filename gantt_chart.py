"""
ui/gantt_chart.py
=================
Gantt chart interaktif menggunakan Plotly.

Dua mode tampilan:
  Mode 1 - Per job   : setiap job punya warna berbeda, mudah dilacak
  Mode 2 - Status    : hijau = tepat waktu, merah = terlambat

Sumbu X  : waktu (tanggal + jam aktual)
Sumbu Y  : stasiun kerja
Tooltip  : detail lengkap setiap operasi saat hover
"""

import plotly.graph_objects as go
from plotly.colors import qualitative
from datetime import datetime, date, timedelta
from features.calendar_utils import menit_ke_tanggal_waktu
from config import STASIUN

WARNA_TEPAT     = "#2ecc71"
WARNA_TERLAMBAT = "#e74c3c"


def _menit_ke_datetime(tanggal_mulai: date, menit: float) -> datetime:
    tgl, wkt = menit_ke_tanggal_waktu(tanggal_mulai, menit)
    jam, mnt = map(int, wkt.split(":"))
    return datetime(tgl.year, tgl.month, tgl.day, jam, mnt)


def buat_gantt(
    hasil_list: list[dict],
    tanggal_mulai: date,
    mode: str = "job",
    judul: str = "Jadwal Produksi",
) -> go.Figure:
    if not hasil_list:
        fig = go.Figure()
        fig.update_layout(title="Tidak ada data jadwal", height=300)
        return fig

    palette = qualitative.Plotly + qualitative.D3 + qualitative.G10
    job_warna = {
        h["id_pesanan"]: palette[i % len(palette)]
        for i, h in enumerate(hasil_list)
    }

    stasiun_urut = sorted(STASIUN.keys())
    y_label = {st: f"St.{st} - {STASIUN[st]}" for st in stasiun_urut}

    bars   = []
    shapes = []
    legend_shown = set()

    for hasil in hasil_list:
        jid     = hasil["id_pesanan"]
        warna   = job_warna[jid] if mode == "job" else (
            WARNA_TEPAT if not hasil["terlambat"] else WARNA_TERLAMBAT
        )

        for st, ops in hasil["schedule"].items():
            x0 = _menit_ke_datetime(tanggal_mulai, ops["start"])
            x1 = _menit_ke_datetime(tanggal_mulai, ops["end"])
            y  = y_label[st]
            durasi_mnt = round(ops["end"] - ops["start"], 1)

            tooltip = (
                f"<b>{jid}</b><br>"
                f"Produk: {hasil['jenis_produk'].capitalize()} ({hasil['jumlah_unit']} unit)<br>"
                f"Stasiun: {STASIUN[st]}<br>"
                f"Mulai: {x0.strftime('%d/%m %H:%M')}<br>"
                f"Selesai: {x1.strftime('%d/%m %H:%M')}<br>"
                f"Durasi: {durasi_mnt:.1f} mnt<br>"
                f"Resource: #{ops['resource']}<br>"
                f"Prioritas: {hasil['prioritas']}<br>"
                f"Status: {'Terlambat' if hasil['terlambat'] else 'Tepat waktu'}"
            )

            show_legend = jid not in legend_shown
            if show_legend:
                legend_shown.add(jid)

            bars.append(go.Bar(
                x=[x1 - x0],
                base=[x0],
                y=[y],
                orientation="h",
                marker=dict(color=warna, opacity=0.85,
                            line=dict(color="white", width=0.5)),
                hovertemplate=tooltip + "<extra></extra>",
                name=jid,
                legendgroup=jid,
                showlegend=show_legend,
                text=jid if durasi_mnt > 30 else "",
                textposition="inside",
                textfont=dict(size=9, color="white"),
                insidetextanchor="middle",
            ))

        # Deadline marker
        dl_dt = _menit_ke_datetime(tanggal_mulai, hasil["deadline_mnt"])
        shapes.append(dict(
            type="line",
            x0=dl_dt, x1=dl_dt,
            y0=-0.5, y1=len(stasiun_urut) - 0.5,
            line=dict(
                color=WARNA_TERLAMBAT if hasil["terlambat"] else "#95a5a6",
                width=1, dash="dot",
            ),
            opacity=0.6,
        ))

    fig = go.Figure(data=bars)
    fig.update_layout(
        title=dict(text=judul, font=dict(size=14)),
        barmode="overlay",
        height=max(400, len(stasiun_urut) * 55 + 100),
        xaxis=dict(
            title="Waktu", type="date",
            tickformat="%d/%m %H:%M", tickangle=-30,
            showgrid=True, gridcolor="#f0f0f0",
        ),
        yaxis=dict(
            title="Stasiun Kerja",
            categoryorder="array",
            categoryarray=list(reversed([y_label[st] for st in stasiun_urut])),
            showgrid=True, gridcolor="#f0f0f0",
        ),
        shapes=shapes,
        legend=dict(
            title="Pesanan", orientation="v",
            x=1.01, y=1, xanchor="left", font=dict(size=10),
        ),
        margin=dict(l=180, r=160, t=60, b=80),
        plot_bgcolor="white", paper_bgcolor="white",
        hoverlabel=dict(bgcolor="white", font_size=12),
    )
    _tambah_blok_minggu(fig, tanggal_mulai, hasil_list)
    return fig


def _tambah_blok_minggu(fig, tanggal_mulai, hasil_list):
    if not hasil_list:
        return
    semua_end = [ops["end"] for h in hasil_list for ops in h["schedule"].values()]
    if not semua_end:
        return
    mnt_max = max(semua_end)
    tgl_akhir, _ = menit_ke_tanggal_waktu(tanggal_mulai, mnt_max)
    tgl_akhir += timedelta(days=1)
    current = tanggal_mulai
    while current <= tgl_akhir:
        if current.weekday() == 6:
            x0 = datetime(current.year, current.month, current.day, 0, 0)
            x1 = datetime(current.year, current.month, current.day, 23, 59)
            fig.add_vrect(
                x0=x0, x1=x1, fillcolor="gray", opacity=0.08,
                layer="below", line_width=0,
                annotation_text="Minggu", annotation_position="top left",
                annotation_font_size=9, annotation_font_color="gray",
            )
        current += timedelta(days=1)
