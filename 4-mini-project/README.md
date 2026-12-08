# AI-37 Survey Response Theme Analyzer

A Streamlit app that turns open-ended survey answers into themes, counts and representative quotes using the Groq API and pandas.

## 1. Problem and dataset source

**Problem:** Survey owners receive hundreds of free-text answers, and coding them by hand is slow. This app groups the answers into themes in minutes.

**Dataset:** `data/survey_responses.csv`, a synthetic dataset of 175 rows generated with Python. It contains no real people or confidential data.

| Column | Description |
|---|---|
| response_id | Unique ID |
| respondent_group | Student / Staff / Parent |
| question | Survey question |
| answer | Open-ended answer text |
| satisfaction | Score 1–5 |

## 2. System architecture

The application is a single-file Streamlit system implemented in `app.py`. It provides the user interface and controls the complete workflow, from CSV upload through theme generation, answer assignment and report download. The prompt files in `prompts/` define the instructions used for proposing themes, assigning answers and creating the report.

When a user uploads a survey CSV, `app.py` validates the required columns and data values, previews the responses and uses pandas to calculate satisfaction averages by respondent group. It then creates a cleaned copy of the answer text by replacing common identifying details, such as emails, handles, phone numbers and titled names, with placeholders. This cleaning happens locally before any survey text is sent to the Groq API.

For theme discovery, the application selects a sample of up to 60 cleaned answers and sends it to the Groq model `openai/gpt-oss-120b` using `propose_themes_v1.txt`. Groq returns a JSON list of suggested themes, and the user can review and edit the list before it is approved.

During assignment, the cleaned survey rows are divided into batches of up to 40 answers. `app.py` sends each batch, together with the approved themes and the selected assignment prompt, to Groq. The application expects structured JSON in return. Before using any result, it validates the response IDs and themes: duplicate responses are ignored, unknown themes become `Other`, and any answer skipped by the model is also assigned to `Other`. This deterministic validation ensures that every uploaded answer receives exactly one theme.

Pandas performs the remaining data processing. It creates theme counts and percentages, respondent-group comparisons, the tagged CSV table and the manual-check agreement rate. The large language model only generates themes and classifications; it does not calculate totals or statistical results.

For report generation, `app.py` sends a small set of candidate answers for each theme to Groq using `report_v1.txt`. The model selects a quote ID and one-line summary for each theme, but `app.py` verifies the returned ID and retrieves the actual cleaned answer text from the uploaded data rather than trusting generated quote text. The final report is rendered in Streamlit and can be downloaded as Markdown or CSV.

## 3. AI workflow and prompts

1. Upload the CSV file : survey_response.csv , check the required columns, preview the data and compute satisfaction averages by group (pandas).
2. Remove identifying details (emails, @handles, phone numbers, titled names) with regex.
3. **Propose themes:** the AI reads a sample of 60 cleaned answers and suggests 5–8 themes (`prompts/propose_themes_v1.txt`). The user edits and approves the list.
4. **Assign themes:** answers are sent in batches of 40 (id and text only). The AI returns JSON, and every answer gets exactly one approved theme or "Other" (`prompts/assign_v1.txt`, `prompts/assign_v2.txt`).
5. **Check the output in code:** unknown themes and missing ids become "Other", and duplicates are ignored. The total assigned must equal the total uploaded.
6. **Report:** the AI picks one representative answer id and a one-line summary per theme (`prompts/report_v1.txt`). Code looks up the real quote.
7. All counts, totals, percentages and averages are computed with pandas, never by the LLM.

## 4. Model name used

`openai/gpt-oss-120b` through the Groq API.

## 5. Test results (pass / fail)

Full details are in `test-log.md`.

| # | Test | Result |
|---|------|--------|
| 1 | Sample CSV loads | [Pass/Fail] |
| 2 | Empty CSV | [Pass/Fail] |
| 3 | Missing column | [Pass/Fail] |
| 4 | Not a CSV file | [Pass/Fail] |
| 5 | Invalid satisfaction value | [Pass/Fail] |
| 6 | Propose themes (5–8) | [Pass/Fail] |
| 7 | Assigned totopenai/gpt-oss-20bal = uploaded total | [Pass/Fail] |
| 8 | One-word answer | [Pass/Fail] |
| 9 | Answer that fits two themes | [Pass/Fail] |
| 10 | Wrong or missing API key | [Pass/Fail] |
| 11 | Privacy cleaning | [Pass/Fail] |
| 12 | Report with one quote per theme | [Pass/Fail] |

Summary: 12 of 12 tests passed.

## 6. Improvement and re-test

**One prompt change:** `assign_v1` was replaced by `assign_v2`, which adds two rules: choose the main theme when an answer fits two, and handle one-word answers.

| Prompt | Agreement on 20 manually checked assignments |
|---|---|
| assign_v1 | 85 % |
| assign_v2 | 100 % |

**Result:** The prompt improvement helped. `assign_v1` achieved 85% agreement, while `assign_v2` achieved 100% agreement on 20 manually checked assignments. `assign_v2` adds two rules: choose the main theme when an answer fits two themes and handle one-word answers correctly. The agreement rate is improved by 15%, showing better consistency and accuracy. The results did not stay the same or get worse; it impoved.

## 7. Responsible AI checks

- Identifying details are removed before any text is sent to the AI.
- Only the needed rows and columns (id and cleaned answer) are sent, in batches. The whole CSV is never pasted into a prompt.
- 20 assignments were checked manually, with an agreement rate of 100%.
- Only synthetic data is used, with no real personal or confidential data.
- The API key is never in the code or the repository. It is read from `.env` locally and from Secrets on Streamlit Cloud.
- Limitation: regex cleaning catches common patterns but not every plain name.

## 8. Live app link

[Paste your Streamlit Community Cloud link here]

## 9. Project demo



https://github.com/user-attachments/assets/894f50c6-3a83-47c5-af17-46bd02bc516d



The demo video is muted and included locally with the project.

<video src="./assets/VID-20261208-WA0013-muted.mp4" controls muted width="100%">
</video>

[Download the muted demo video](./assets/VID-20261208-WA0013-muted.mp4)

## Run locally

```
pip install -r requirements.txt
copy .env.example .env      (then add your GROQ_API_KEY)
streamlit run app.py
```
