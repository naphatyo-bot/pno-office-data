import pandas as pd
import requests
import streamlit as st

SHEET_ID = "17PlF8hjbYEzNpj41cxEUNcavmdK0hts_LsgrG4K9A2M"
DEFAULT_GID = "0"
OFFICE_PASSWORDS = "1234"

st.set_page_config(page_title="ข้อมูล ปณอ. แต่ละที่ทำการ", layout="wide")


def get_admin_credentials() -> tuple[str, str]:
    auth_cfg = st.secrets.get("auth", {})
    admin_user = str(auth_cfg.get("admin_username", "admin"))
    admin_pass = str(auth_cfg.get("admin_password", "admin1234"))
    return admin_user, admin_pass


@st.cache_data(show_spinner="กำลังดึงข้อมูลจาก Google Sheets...")
def load_sheet_via_csv(sheet_id: str, gid: str, cache_bust: int) -> pd.DataFrame:
    url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/export"
        f"?format=csv&gid={gid}&v={cache_bust}"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    from io import StringIO

    df = pd.read_csv(StringIO(resp.text), dtype=str).fillna("")
    df.columns = [c.strip() for c in df.columns]
    return df


@st.cache_data(show_spinner="กำลังดึงข้อมูลผ่าน Service Account...")
def load_sheet_via_service_account(
    sheet_id: str, worksheet_name: str, cache_bust: int
) -> pd.DataFrame:
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=scopes
    )
    client = gspread.authorize(creds)
    sh = client.open_by_key(sheet_id)
    ws = sh.worksheet(worksheet_name) if worksheet_name else sh.sheet1
    records = ws.get_all_records()
    df = pd.DataFrame(records).astype(str).fillna("")
    df.columns = [c.strip() for c in df.columns]
    return df


def find_postcode_column(df: pd.DataFrame) -> str | None:
    candidates = [
        "รหัสไปรษณีย์",
        "รหัส ปณ.",
        "รหัสที่ทำการ",
        "postcode",
        "postal_code",
        "zip",
    ]
    for col in df.columns:
        if col.strip().lower() in [c.lower() for c in candidates]:
            return col
    return None


def login_screen() -> None:
    st.title("เข้าสู่ระบบ — ข้อมูล ปณอ. แต่ละที่ทำการ")
    st.caption(
        "ผู้ดูแลระบบ (Admin) ใช้บัญชีผู้ดูแล | ที่ทำการใช้ Username เป็นรหัสไปรษณีย์ และ Password เป็น 1234"
    )

    with st.form("login_form"):
        role = st.radio(
            "ประเภทผู้ใช้งาน",
            ["ที่ทำการ (รหัสไปรษณีย์)", "Admin (ผู้อัปเดตข้อมูล)"],
            horizontal=True,
        )
        username = st.text_input("Username (รหัสไปรษณีย์ หรือ ชื่อ Admin)").strip()
        password = st.text_input("Password", type="password").strip()
        submitted = st.form_submit_button("เข้าสู่ระบบ")

    if not submitted:
        return

    admin_user, admin_pass = get_admin_credentials()

    if role.startswith("Admin"):
        if username == admin_user and password == admin_pass:
            st.session_state["auth"] = {"role": "admin", "user": username}
            st.rerun()
        else:
            st.error("ชื่อผู้ใช้หรือรหัสผ่าน Admin ไม่ถูกต้อง")
    else:
        if username and password == OFFICE_PASSWORDS:
            st.session_state["auth"] = {"role": "office", "user": username}
            st.rerun()
        else:
            st.error("กรุณากรอกรหัสไปรษณีย์ และใช้รหัสผ่าน 1234")


def main() -> None:
    if "cache_bust" not in st.session_state:
        st.session_state["cache_bust"] = 0

    if "auth" not in st.session_state:
        login_screen()
        return

    auth = st.session_state["auth"]
    role = auth["role"]
    user = auth["user"]

    with st.sidebar:
        st.markdown(f"**ผู้ใช้งาน:** `{user}`")
        st.markdown(f"**สิทธิ์:** `{'Admin' if role == 'admin' else 'ที่ทำการ'}`")

        gid = DEFAULT_GID
        worksheet_name = ""
        use_service_account = "gcp_service_account" in st.secrets

        if role == "admin":
            st.divider()
            st.subheader("ตั้งค่าการดึงข้อมูล (Admin)")
            gid = st.text_input("GID ของชีต", value=DEFAULT_GID)
            if use_service_account:
                worksheet_name = st.text_input("ชื่อแท็บ (ถ้าใช้ Service Account)", value="")

            if st.button("อัปเดตข้อมูลจาก Google Sheets ตอนนี้", type="primary"):
                st.session_state["cache_bust"] += 1
                load_sheet_via_csv.clear()
                if use_service_account:
                    load_sheet_via_service_account.clear()
                st.rerun()

        st.divider()
        if st.button("ออกจากระบบ"):
            del st.session_state["auth"]
            st.rerun()

    st.title("ข้อมูล ปณอ. แต่ละที่ทำการ")

    try:
        if "gcp_service_account" in st.secrets:
            df = load_sheet_via_service_account(
                SHEET_ID, worksheet_name, st.session_state["cache_bust"]
            )
        else:
            df = load_sheet_via_csv(
                SHEET_ID, gid, st.session_state["cache_bust"]
            )
    except Exception as exc:
        st.error(f"ไม่สามารถดึงข้อมูลจาก Google Sheets ได้: {exc}")
        st.info(
            "ตรวจสอบว่าชีตเปิดสิทธิ์ให้เข้าถึงได้ หรือตั้งค่า `[gcp_service_account]` ใน Streamlit Secrets แล้ว"
        )
        return

    if df.empty:
        st.warning("ไม่พบข้อมูลใน Google Sheets")
        return

    postcode_col = find_postcode_column(df)
    if postcode_col is None:
        st.error(
            "ไม่พบคอลัมน์รหัสไปรษณีย์ในชีต (รองรับชื่อ: รหัสไปรษณีย์, รหัส ปณ., รหัสที่ทำการ, postcode)"
        )
        st.dataframe(df.head(5), use_container_width=True)
        return

    df[postcode_col] = df[postcode_col].astype(str).str.strip()

    if role == "admin":
        postcodes = ["ทั้งหมด"] + sorted(
            [p for p in df[postcode_col].unique() if p != ""]
        )
        selected_code = st.selectbox("กรองตามรหัสไปรษณีย์", postcodes)
        view_df = (
            df if selected_code == "ทั้งหมด" else df[df[postcode_col] == selected_code]
        )
    else:
        view_df = df[df[postcode_col] == user]
        if view_df.empty:
            st.warning(f"ไม่พบข้อมูลของรหัสไปรษณีย์ `{user}` ในชีต")
            return

    col1, col2 = st.columns(2)
    col1.metric("จำนวนแถวที่แสดง", len(view_df))
    col2.metric("รหัสไปรษณีย์ที่ดู", "ทั้งหมด" if role == "admin" and selected_code == "ทั้งหมด" else user)

    st.dataframe(view_df, use_container_width=True)

    if role == "admin":
        st.caption(
            f"ลิงก์ต้นฉบับ: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={gid}#gid={gid}"
        )


if __name__ == "__main__":
    main()
