# Test Log

| # | Input | Expected | Result (Pass/Fail) | Notes |
|---|-------|----------|--------------------|-------|
| 1 | data/survey_responses.csv | Loads, preview and averages shown | pass | CSV loaded successfully |
| 2 | Empty CSV (headers only) | "The file is empty." | pass | Empty file handled correctly |
| 3 | CSV missing the answer column | Missing columns error | pass  | Missing columns detected correctly |
| 4 | Not a CSV file | Clear read error | pass | Invalid file handled without crash |
| 5 | satisfaction = 7 in one row | Error: must be 1 to 5 | pass | Invalid satisfaction value rejeted |
| 6 | Propose themes | 5 to 8 themes | pass | Thems generated successfully |
| 7 | Assign themes, all rows | assigned total = uploaded total | pass | All rows assign correctly |
| 8 | One-word answer ("Good") | Exactly one theme or Other | pass | One_word answer handled correctly |
| 9 | Answer fitting two themes | Exactly one theme | pass | Only one matching theme assigned |
| 10 | Wrong or missing GROQ_API_KEY | Clear error, no crash | pass | Invalid API key handled safely |
| 11 | Row with email / @handle / phone | Replaced with placeholders | pass | Personal information replaced with placeholders |
| 12 | Generate report | One quote per theme | pass  | Report generated with one quote per theme |

## Prompt improvement (ONE change)
- Change: assign_v1 -> assign_v2
- Agreement (20 checked) with v1: 85 %
- Agreement (20 checked) with v2: 100 %
- Did it help?
YES, the improvement helped. The agreement rate is improved by 15%, showing better consistency and accuracy.