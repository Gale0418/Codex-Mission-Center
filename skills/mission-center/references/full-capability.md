# FULL CAPABILITY MOBILIZATION | 全能力動員

Trigger (user's original wording): **盡可能把你所有能力都用上**. Also `/full-capability` or an explicit request for autonomous comprehensive exploration/testing. An optional cross-cutting execution overlay within an invoked Skill, not a new agent, native slash command, hidden capability unlock, new model/effort setting, or background service. Interpret actual intent; quoted, explanatory, negated and read-only requests must not become write tasks.

## Prompt

盡可能把你所有能力都用上，進行自主、全方位探索、實作、測試與最佳化。主動盤點目前實際可用、相關且已授權的工具、技能、研究、推理、執行環境與協作方法。不要因為習慣第一種解法而忽略其他可以補足證據缺口的方法。能透過普通程式可靠完成的重複工作交給程式，不用模型逐筆處理。需要時實際啟動、操作、觀察、截圖、渲染、聆聽、量測、搜尋反例、修復、重跑；保留原有優點。完成以證據為準，不以工具數量、文字量、開了幾個分身或自我評價為準。

## Capability coverage, not tool-call quota

For a nontrivial task, identify outcome, existing acceptance criteria and highest-risk unknowns, then enumerate capability *classes* relevant to closing them. For each, record use + expected evidence, not applicable + reason, or unavailable/unauthorized + substitute and remaining gap. Compact notes suffice; don't load every Skill, call every tool or dispatch all agents just to populate a list.

| Class | Relevant examples / evidence |
| --- | --- |
| Context / knowledge | Local repository, existing instructions, decisions, critical lessons and evidence; bounded retrieval, versioned anchors. |
| Research / reasoning | Prior Art, primary sources, community anecdotes, counterfactuals, alternative hypotheses; source and uncertainty. External access requires existing authorization; offline default intact. |
| Tools / skills | Discover available host tools and applicable installed skills; use actual capability only, no invented API or installation. |
| Execution | Reproduce, patch, build, run tests, launch actual target; commands, exit status, artifacts; no claims based on code alone. |
| Perception | Inspect actual screenshot/render/video/audio/interaction at representative conditions if relevant and supported; do not claim viewing/listening without access. |
| Experiment / performance | Baseline, matched cases, ablation, property tests, failure trace/replay, profiling and target-device measures; avoid arbitrary numeric targets or metric gaming. |
| Independent collaboration | Independent bounded lanes, blind review, arbiter under existing authorization; serial fallback explicitly non-independent, never substitute simulated viewpoints for required real critic seats. |
| Security / accessibility / reliability | Relevant permission boundaries, privacy, error/retry, disabled/offline states, persistence, keyboard/assistive paths, regressions. |
| Learning / handoff | Update existing evidence, reusable regression and verified lessons when authorized; checkpoint with unresolved gaps. |

Use the cheapest reliable evidence method first, escalate only when residual risk or expected verified improvement justifies it. Distinguish available from exercised. Read-only scope remains read-only. Use sandbox/fixtures, not real user data or live services unless separately authorized. Do not force network, installs, paid calls, publishing, destructive work, extra quota, model switches, or data collection. Never invent a remaining quota: honor explicit caps and any applicable user-owned stopping preference, use actual host telemetry if available and mark unknown otherwise. Do not consume reserve merely because the user asked for intensity. Follow existing [standing authorization](agent-orchestration.md#standing-authorization-and-resource-policy); no extra numeric-budget questions when authorization exists, no new rights inferred from this phrase.

If native Goals are supported and the user wants persistent goal work, use its scoped finish line; otherwise use existing Mission Center evidence/continuity. No claim of tool availability or automatic background execution. Iterate observe -> hypothesis -> smallest useful action -> real verification -> decide. Preserve must-keep constraints and fixed acceptance criteria; use focused rechecks after repair and final real evidence. Stop on success, user stop, budget/platform limits, material blockers or demonstrated lack of progress; checkpoint incomplete work and disclose required unknowns. Existing approval, review, Done, and closeout gates are unchanged.

See [research provenance](product-excellence/sources.md) and [evaluation plan](product-excellence/evaluation.md); no measured capability uplift or token savings is claimed.
