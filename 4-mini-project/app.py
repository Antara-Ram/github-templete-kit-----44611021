"""AI-37 Survey Response Theme Analyzer - Streamlit + Groq API + pandas (single file)."""
import json
import os
import re
from pathlib import Path
 
import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from groq import Groq
 
 
REQUIRED = ["response_id", "respondent_group", "question", "answer", "satisfaction"]
PROMPT_DIR = Path(__file__).parent / "prompts"
 
 
class LLMError(Exception):
    pass
 
 
# ---------- data handling ----------
def validate(df: pd.DataFrame) -> list[str]:
    errors = []
    if df.empty:
        return ["The file is empty."]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        return [f"Missing required columns: {', '.join(missing)}"]
    if df["answer"].dropna().astype(str).str.strip().eq("").all() or df["answer"].isna().all():
        errors.append("The 'answer' column has no text.")
    sat = pd.to_numeric(df["satisfaction"], errors="coerce")
    if sat.isna().any() or not sat.between(1, 5).all():
        errors.append("'satisfaction' must be a number from 1 to 5 in every row.")
    if df["response_id"].duplicated().any():
        errors.append("'response_id' values must be unique.")
    return errors
 
 
def satisfaction_by_group(df: pd.DataFrame) -> pd.DataFrame:
    out = (df.assign(satisfaction=pd.to_numeric(df["satisfaction"]))
             .groupby("respondent_group")["satisfaction"]
             .agg(responses="count", average="mean").round(2).reset_index())
    return out
 
 
# ---------- privacy ----------
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
HANDLE_RE = re.compile(r"(?<!\w)@\w[\w.]*")
PHONE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")
TITLE_NAME_RE = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sir|Madam)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")
 
 
def clean_text(text) -> str:
    t = str(text)
    t = EMAIL_RE.sub("[email]", t)
    t = HANDLE_RE.sub("[user]", t)
    t = PHONE_RE.sub("[phone]", t)
    t = TITLE_NAME_RE.sub("[name]", t)
    return t.strip()
 
 
# ---------- LLM ----------
def load_prompt(name: str) -> str:
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8")
 
 
def _parse_json(raw: str):
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    return json.loads(raw)
 
 
def chat_json(client, model: str, system: str, user: str):
    """One JSON call with one retry. Raises LLMError with a clear message."""
    last = None
    for _ in range(2):
        try:
            resp = client.chat.completions.create(
                model=model, temperature=0, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            )
            content = resp.choices[0].message.content
            if not content or not content.strip():
                raise ValueError("empty response from the model")
            return _parse_json(content)
        except Exception as e:  # API failure or invalid JSON
            last = e
    raise LLMError(f"The AI call failed after a retry: {last}")
 
 
def propose_themes(client, model, sample_answers: list[str], prompt: str) -> list[str]:
    data = chat_json(client, model, prompt, json.dumps(sample_answers))
    themes = [str(t).strip() for t in data.get("themes", []) if str(t).strip()]
    themes = list(dict.fromkeys(themes))  # de-duplicate, keep order
    if not 5 <= len(themes) <= 8:
        raise LLMError(f"The AI proposed {len(themes)} themes; 5 to 8 are needed. Try again or edit the list.")
    return themes
 
 
def assign_themes(client, model, df: pd.DataFrame, themes: list[str], prompt: str,
                  batch_size: int = 40, progress=None):
    """df needs columns rid, clean. Returns (series rid->theme, stats dict). Every row gets exactly one theme."""
    system = prompt.replace("{{THEMES}}", json.dumps(themes))
    allowed = set(themes) | {"Other"}
    mapping, fixed = {}, {"invalid_theme": 0, "missing": 0, "duplicate": 0}
    batches = [df.iloc[i:i + batch_size] for i in range(0, len(df), batch_size)]
    for n, b in enumerate(batches, 1):
        items = [{"id": int(r.rid), "text": r.clean} for r in b.itertuples()]
        data = chat_json(client, model, system, json.dumps(items))
        valid_ids = set(b["rid"])
        for a in data.get("assignments", []):
            try:
                i, t = int(a["id"]), str(a["theme"]).strip()
            except (KeyError, ValueError, TypeError):
                continue
            if i not in valid_ids:
                continue
            if i in mapping:
                fixed["duplicate"] += 1
                continue
            if t not in allowed:
                fixed["invalid_theme"] += 1
                t = "Other"
            mapping[i] = t
        for i in valid_ids - set(mapping):  # AI skipped these -> Other (never dropped)
            mapping[i] = "Other"
            fixed["missing"] += 1
        if progress:
            progress(n / len(batches), f"Batch {n}/{len(batches)} done")
    return df["rid"].map(mapping), fixed
 
 
def build_report(client, model, tagged: pd.DataFrame, themes: list[str], prompt: str) -> pd.DataFrame:
    """LLM picks the best quote id + summary per theme; code verifies the id and fills in text/counts."""
    payload = {}
    for t in themes:
        sub = tagged[tagged["theme"] == t].head(5)
        if len(sub):
            payload[t] = [{"id": int(r.rid), "text": r.clean} for r in sub.itertuples()]
    picks = {}
    if payload:
        data = chat_json(client, model, prompt, json.dumps(payload))
        for item in data.get("report", []):
            picks[str(item.get("theme", "")).strip()] = item
    rows = []
    total = len(tagged)
    for t in themes + ["Other"]:
        sub = tagged[tagged["theme"] == t]
        if sub.empty:
            continue
        item = picks.get(t, {})
        qid = item.get("quote_id")
        match = sub[sub["rid"] == qid] if isinstance(qid, int) else sub.iloc[0:0]
        quote = (match.iloc[0]["clean"] if len(match) else sub.iloc[0]["clean"])
        rows.append({"theme": t, "count": len(sub), "percent": round(len(sub) / total * 100, 1),
                     "summary": str(item.get("summary", "")).strip(), "quote": quote})
    return pd.DataFrame(rows)
 
 
def report_markdown(report: pd.DataFrame, total: int) -> str:
    lines = ["# Survey Theme Report", "", f"Total answers analysed: {total}", ""]
    for r in report.itertuples():
        lines += [f"## {r.theme} ({r.count} answers, {r.percent}%)", "",
                  r.summary or "_No summary returned._", "", f"> {r.quote}", ""]
    return "\n".join(lines)
 
 
# ================= STREAMLIT UI =================
 
 
load_dotenv()
st.set_page_config(page_title="Survey Theme Analyzer", layout="wide")
st.title("Survey Response Theme Analyzer")
st.caption("Upload survey answers, approve the themes, and get counts, quotes and a report.")
 
# ---------- sidebar ----------
with st.sidebar:
    st.header("Settings")
    model = st.text_input("Groq model", "openai/gpt-oss-120b")
    assign_prompt = st.selectbox("Assignment prompt", ["assign_v1", "assign_v2"], index=1,
                                 help="v1 = original, v2 = adds rules for two-theme and one-word answers")
    batch_size = st.slider("Batch size", 10, 60, 40, 5)
 
 
def get_client():
    key = os.getenv("GROQ_API_KEY")
    if not key:
        try:
            key = st.secrets["GROQ_API_KEY"]
        except Exception:
            key = None
    if not key:
        st.error("GROQ_API_KEY not found. Add it to .env (local) or to the app Secrets (cloud).")
        st.stop()
    return Groq(api_key=key)
 
 
# ---------- 1. upload ----------
file = st.file_uploader("Upload survey_responses.csv", type=["csv"])
if file is None:
    st.info("Upload a CSV with columns: " + ", ".join(REQUIRED))
    st.stop()
 
try:
    raw = pd.read_csv(file)
except Exception as e:
    st.error(f"Could not read this file as CSV: {e}")
    st.stop()
 
errors = validate(raw)
if errors:
    for e in errors:
        st.error(e)
    st.stop()
 
file_key = f"{file.name}-{file.size}"
if st.session_state.get("file_key") != file_key:  # new file -> reset results
    st.session_state.clear()
    st.session_state["file_key"] = file_key
 
df = raw.copy()
df["rid"] = range(1, len(df) + 1)
df["clean"] = df["answer"].map(clean_text)  # identifying details removed
 
st.subheader("1. Data preview")
st.dataframe(raw, use_container_width=True)
st.write(f"**{len(df)} answers** loaded.")
 
st.subheader("Satisfaction average by group")
sat = satisfaction_by_group(raw)
c1, c2 = st.columns(2)
c1.dataframe(sat, use_container_width=True, hide_index=True)
c2.bar_chart(sat.set_index("respondent_group")["average"])
 
# ---------- Custom search across ALL response topics ----------
st.subheader("Search")

custom_instruction = st.text_input(
    "What would you like to find?",
    placeholder="Search",
    key="custom_search_instruction",
)
all_groups = sorted(df["respondent_group"].dropna().unique().tolist())
pick_groups = st.multiselect(
    "Respondent group",
    all_groups,
    default=all_groups,
    key="custom_search_groups",
)
if st.button("Search responses", type="primary", disabled=not custom_instruction.strip()):
    try:
        client = get_client()
        matches = []
        search_rows = df[["rid", "question", "clean"]].copy()
        batch_size_search = 40
        batches = [
            search_rows.iloc[i:i + batch_size_search]
            for i in range(0, len(search_rows), batch_size_search)
        ]

        search_system = (
            "You are a survey-response search assistant. The user gives a custom search "
            "instruction. Identify every response that genuinely matches the instruction, "
            "using both the survey question and answer. Understand synonyms and meaning, "
            "not only exact keywords. Follow the user's requested topic, sentiment, or "
            "condition. Do not invent matches. Return only valid JSON in this format: "
            '{"matching_ids": [1, 2]}. If none match, return an empty list.'
        )

        progress = st.progress(0.0, text="Searching responses...")
        for batch_number, batch in enumerate(batches, 1):
            payload = [
                {
                    "id": int(row.rid),
                    "question": clean_text(row.question),
                    "answer": str(row.clean),
                }
                for row in batch.itertuples(index=False)
            ]
            result = chat_json(
                client,
                model,
                search_system,
                json.dumps({
                    "instruction": custom_instruction.strip(),
                    "responses": payload,
                }),
            )
            valid_ids = set(batch["rid"].astype(int).tolist())
            for response_id in result.get("matching_ids", []):
                try:
                    response_id = int(response_id)
                except (TypeError, ValueError):
                    continue
                if response_id in valid_ids:
                    matches.append(response_id)
            progress.progress(
                batch_number / len(batches),
                text=f"Checked batch {batch_number}/{len(batches)}",
            )

        st.session_state["custom_search_ids"] = sorted(set(matches))
        st.session_state["custom_search_text"] = custom_instruction.strip()
    except LLMError as e:
        st.error(f"Search could not be completed: {e}")
    except Exception as e:
        st.error(f"Search failed: {e}")

if "custom_search_ids" in st.session_state:
    found = df[
        df["rid"].isin(st.session_state["custom_search_ids"])
        & df["respondent_group"].isin(pick_groups)
    ]
    st.write(
        f"**{len(found)} matching responses** for: "
        f"*{st.session_state.get('custom_search_text', '')}*"
    )
    if len(found):
        view = found[
            ["response_id", "respondent_group", "question", "clean", "satisfaction"]
        ].rename(columns={"clean": "answer"})
        st.dataframe(view, use_container_width=True, hide_index=True)
        st.write("Matches by respondent group")
        st.bar_chart(found["respondent_group"].value_counts())
        st.download_button(
            "Download matches (.csv)",
            view.to_csv(index=False).encode("utf-8"),
            "search_matches.csv",
            "text/csv",
        )
    else:
        st.info("No matching responses were found for this instruction and respondent-group selection.")
else:
    st.caption("Enter any topic or instruction above, then click 'Search responses'.")

# ---------- 2. themes ----------
st.subheader("2. Themes")
if st.button("Propose themes from a sample"):
    sample = df["clean"].sample(min(60, len(df)), random_state=1).tolist()  # only answers are sent
    try:
        with st.spinner("Asking the AI for themes..."):
            st.session_state["themes_text"] = "\n".join(
                propose_themes(get_client(), model, sample, load_prompt("propose_themes_v1")))
    except LLMError as e:
        st.error(str(e))
 
themes_text = st.text_area("Approved themes (one per line, 5 to 8). Edit freely.",
                           value=st.session_state.get("themes_text", ""), height=170)
themes = list(dict.fromkeys(t.strip() for t in themes_text.splitlines() if t.strip()))
if themes and not 5 <= len(themes) <= 8:
    st.warning(f"You have {len(themes)} themes. Use between 5 and 8.")
 
# ---------- 3. assign ----------
st.subheader("3. Assign every answer to one theme")
if st.button("Assign themes", type="primary", disabled=not 5 <= len(themes) <= 8):
    bar = st.progress(0.0)
    try:
        theme_col, fixed = assign_themes(
            get_client(), model, df, themes, load_prompt(assign_prompt), batch_size,
            progress=lambda p, msg: bar.progress(p, text=msg))
        tagged = df.assign(theme=theme_col)
        st.session_state.update(tagged=tagged, fixed=fixed, used_themes=themes,
                                used_prompt=assign_prompt, report=None)
    except LLMError as e:
        st.error(str(e))
 
if "tagged" not in st.session_state:
    st.stop()
 
tagged = st.session_state["tagged"]
used_themes = st.session_state["used_themes"]
fixed = st.session_state["fixed"]
 
# ---------- 4. results ----------
st.subheader("4. Results")
counts = (tagged.groupby("theme").size().rename("count").reset_index()
          .sort_values("count", ascending=False))
counts["percent"] = (counts["count"] / len(tagged) * 100).round(1)
assigned_total = int(counts["count"].sum())  # all numbers come from pandas
if assigned_total == len(df):
    st.success(f"Check passed: {assigned_total} assigned = {len(df)} uploaded.")
else:
    st.error(f"Count mismatch: {assigned_total} assigned vs {len(df)} uploaded.")
if sum(fixed.values()):
    st.warning(f"AI output fixed by code: {fixed['missing']} missing -> Other, "
               f"{fixed['invalid_theme']} invalid theme -> Other, {fixed['duplicate']} duplicates ignored.")
 
left, right = st.columns(2)
left.dataframe(counts, use_container_width=True, hide_index=True)
by_group = pd.crosstab(tagged["theme"], tagged["respondent_group"])
right.write("Theme frequency by respondent group")
right.bar_chart(by_group)
 
st.write("Theme-tagged table")
out_table = tagged.drop(columns=["rid", "answer"]).rename(columns={"clean": "answer"})
st.dataframe(out_table, use_container_width=True)
st.download_button("Download tagged CSV", out_table.to_csv(index=False).encode("utf-8"),
                   "theme_tagged.csv", "text/csv")
 
# ---------- 5. report ----------
st.subheader("5. Theme report")
if st.button("Generate report with one quote per theme"):
    try:
        st.session_state["report"] = build_report(
            get_client(), model, tagged, used_themes, load_prompt("report_v1"))
    except LLMError as e:
        st.error(str(e))
report = st.session_state.get("report")
if report is not None:
    md = report_markdown(report, len(tagged))
    st.markdown(md)
    st.download_button("Download report (.md)", md.encode("utf-8"), "theme_report.md", "text/markdown")
 
# ---------- 6. manual check ----------
st.subheader("6. Manual check of 20 assignments")
st.caption("Tick 'agree' when the theme is right. Agreement rate is computed with pandas.")
check = tagged.sample(min(20, len(tagged)), random_state=7)[["rid", "clean", "theme"]].copy()
check["agree"] = False
edited = st.data_editor(check, hide_index=True, use_container_width=True,
                        disabled=["rid", "clean", "theme"], key="check_editor")
rate = edited["agree"].mean() * 100
st.metric("Agreement rate", f"{rate:.0f}%  ({int(edited['agree'].sum())}/{len(edited)})")
st.caption(f"Model: {model} | Assignment prompt: {st.session_state['used_prompt']}")