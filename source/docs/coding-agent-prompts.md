# Coding agent prompts

The code was written with Claude (Anthropic, Claude Opus 5.5, in the Claude app with a code workspace). These are the prompts I gave it, in order. A text I pasted by mistake in my first message (unrelated to the challenge) has been removed.

1. "I have an app challenge at my company … I have test and train dataset and I want you to build it for me"
2. "Sorry, here is the proper pdf guide" (attached: *AI App Challenge — Participant Guide.pdf*)
3. "I have attached zips with test and train datasets. They have folders with datasets" (attached: `train.zip`, `test.zip`)

<!-- Add any later prompts below, e.g. requests for changes after running the solution. -->

## What the agent did with them

- Read the participant guide and the 12 Level 2 questions, and looked at the training bills to learn the three layouts (KE detailed, LESCO/IESCO summary, net-metering variants).
- Proposed and built the architecture described in the README: model transcription, rule-based normalization, consistency checks with one re-read, code-computed statistics and a calculator tool for answers, and a Streamlit UI.
- Hand-labelled the 5 training bills (`eval/expected/`) to measure extraction accuracy, and wrote offline tests that use a fake model.
