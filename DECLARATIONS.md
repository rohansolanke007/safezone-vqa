# Declarations (required by the hackathon rules)

## AI tools used to build this project
- Claude (Anthropic), used in a chat session to write the initial codebase, tests, and documentation.
- Google Antigravity (Gemini 4 Hydrogen), used to audit bugs, implement Phase 4/reporting fixes, expand the pytest suite (`42` tests), and run the full `242`-task Gemini evaluation.
- All generated code was run and tested by the team: [TEAM: confirm after running Docker on a Docker-enabled host]

## Models evaluated by the pipeline
| Name       | Model id                          | Status                                                                               |
|------------|-----------------------------------|--------------------------------------------------------------------------------------|
| mock       | mock-v1                           | Executed offline (`242` image `23.1%`, `242` no_image `24.8%`). Random baseline.     |
| gemini     | gemini-3.5-flash-lite             | Full live evaluation executed (`242` image `93.0%` [0 errors]; `241` no_image `23.2%` [1 HTTP 429 error]). |
| openrouter | REPLACE_WITH_A_VISION_MODEL_ID    | Phase 4 HTTP payload & retry logic unit-tested; live run awaits key & model ID.      |

## Reused components
Pillow, NumPy, OpenCV (headless), Matplotlib, PyYAML, requests, pytest. No pretrained models are
used to generate images, questions or reference answers.
