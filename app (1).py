import base64
import json
import os
import re

import pandas as pd
import streamlit as st
from anthropic import Anthropic

MODEL = "claude-sonnet-5-5"

PROMPT = """Kamu adalah pembaca struk belanja. Baca gambar struk ini dan kembalikan
HANYA JSON valid (tanpa teks lain, tanpa tanda ```) dengan format:

{
  "toko": "nama toko",
  "tanggal": "YYYY-MM-DD atau null jika tidak terbaca",
  "mata_uang": "IDR",
  "item": [
    {"nama": "nama barang", "jumlah": 1, "harga_satuan": 0, "subtotal": 0}
  ],
  "total": 0
}

Aturan:
- Angka ditulis sebagai bilangan bulat/desimal tanpa titik ribuan atau simbol mata uang.
- Jika ada diskon, pajak, atau biaya layanan, masukkan sebagai item tersendiri
  (diskon bernilai negatif).
- Jika ada bagian yang tidak terbaca, isi null, jangan menebak.
- Jika gambar bukan struk, kembalikan {"error": "bukan struk"}.
"""


def get_client():
    key = os.environ.get("ANTHROPIC_API_KEY") or st.session_state.get("api_key")
    if not key:
        return None
    return Anthropic(api_key=key)


def baca_struk(client, image_bytes: bytes, media_type: str) -> dict:
    data = base64.standard_b64encode(image_bytes).decode("utf-8")
    response = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": data,
                        },
                    },
                    {"type": "text", "text": PROMPT},
                ],
            }
        ],
    )
    teks = "".join(b.text for b in response.content if b.type == "text")
    teks = re.sub(r"^```(?:json)?|```$", "", teks.strip(), flags=re.MULTILINE).strip()
    return json.loads(teks)


def rupiah(angka) -> str:
    try:
        return "Rp{:,.0f}".format(float(angka)).replace(",", ".")
    except (TypeError, ValueError):
        return "-"


st.set_page_config(page_title="Pembaca Struk", page_icon="🧾", layout="centered")
st.title("🧾 Pembaca Struk AI")
st.caption("Foto struk, biarkan AI mencatat item dan totalnya.")

with st.sidebar:
    st.header("Pengaturan")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        st.text_input("Anthropic API key", type="password", key="api_key")
    st.info("Foto struk dikirim ke Claude API untuk dibaca. Jangan unggah struk yang memuat data sensitif.")

tab_upload, tab_kamera = st.tabs(["Upload foto", "Ambil foto"])
with tab_upload:
    file = st.file_uploader("Pilih foto struk", type=["jpg", "jpeg", "png", "webp"])
with tab_kamera:
    foto = st.camera_input("Foto struk")

sumber = file or foto

if sumber:
    st.image(sumber, caption="Struk", use_container_width=True)

    if st.button("Baca struk", type="primary"):
        client = get_client()
        if client is None:
            st.error("Masukkan API key di sidebar dulu.")
        else:
            media_type = sumber.type or "image/jpeg"
            with st.spinner("Membaca struk..."):
                try:
                    st.session_state["hasil"] = baca_struk(
                        client, sumber.getvalue(), media_type
                    )
                except json.JSONDecodeError:
                    st.error("AI mengembalikan format yang tidak bisa dibaca. Coba lagi atau gunakan foto yang lebih jelas.")
                except Exception as e:
                    st.error(f"Terjadi kesalahan: {e}")

hasil = st.session_state.get("hasil")
if hasil:
    if hasil.get("error"):
        st.warning("Gambar ini sepertinya bukan struk.")
    else:
        st.subheader("Hasil")
        col1, col2 = st.columns(2)
        toko = col1.text_input("Toko", value=hasil.get("toko") or "")
        tanggal = col2.text_input("Tanggal (YYYY-MM-DD)", value=hasil.get("tanggal") or "")

        df = pd.DataFrame(hasil.get("item") or [])
        for kolom in ["nama", "jumlah", "harga_satuan", "subtotal"]:
            if kolom not in df.columns:
                df[kolom] = None
        df = df[["nama", "jumlah", "harga_satuan", "subtotal"]]

        st.caption("Tabel bisa diedit kalau ada yang salah baca.")
        df_edit = st.data_editor(df, num_rows="dynamic", use_container_width=True)

        total_hitung = pd.to_numeric(df_edit["subtotal"], errors="coerce").sum()
        st.metric("Total (dari tabel)", rupiah(total_hitung))
        if hasil.get("total") is not None:
            st.caption(f"Total tertera di struk: {rupiah(hasil['total'])}")
            if abs(float(hasil["total"]) - total_hitung) > 1:
                st.warning("Total tabel berbeda dengan total di struk. Periksa kembali itemnya.")

        out = df_edit.copy()
        out.insert(0, "tanggal", tanggal)
        out.insert(0, "toko", toko)
        st.download_button(
            "Unduh CSV",
            out.to_csv(index=False).encode("utf-8"),
            file_name="struk.csv",
            mime="text/csv",
        )
