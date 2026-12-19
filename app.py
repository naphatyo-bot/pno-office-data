import pandas as pd
import streamlit as st

st.set_page_config(page_title="ข้อมูล ปณอ. แต่ละที่ทำการ", layout="wide")
st.title("ข้อมูล ปณอ. แต่ละที่ทำการ")

# ตัวอย่างข้อมูลเบื้องต้น (เปลี่ยนเป็นโหลดไฟล์ CSV/Excel หรือ Google Sheets ได้)
data = [
    {"ที่ทำการ": "ปณอ. ตัวอย่าง 1", "รหัส": "PNO-01", "สถานะ": "ปกติ", "ยอด ปณอ.": 120},
    {"ที่ทำการ": "ปณอ. ตัวอย่าง 2", "รหัส": "PNO-02", "สถานะ": "รอตรวจ", "ยอด ปณอ.": 85},
]
df = pd.DataFrame(data)

offices = ["ทั้งหมด"] + sorted(df["ที่ทำการ"].unique().tolist())
selected = st.selectbox("เลือกที่ทำการ", offices)

view_df = df if selected == "ทั้งหมด" else df[df["ที่ทำการ"] == selected]

col1, col2 = st.columns(2)
col1.metric("จำนวนที่ทำการ", len(view_df))
col2.metric("ยอด ปณอ. รวม", int(view_df["ยอด ปณอ."].sum()))

st.dataframe(view_df, use_container_width=True)
