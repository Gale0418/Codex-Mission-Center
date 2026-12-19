# Mission Center optional external OTA companion

Mission Center's formal plugin is Rust-only, checksum-verified and offline. Its existing frozen package, selector, install/publish, reconciliation, registration and receipt-bound rollback remain authoritative. This separately maintained standard-library companion is **source-only**: never package it into the native plugin, require it for normal tasks, or use it as a fallback runtime. It is not a daemon. No telemetry, project data, task records, credentials or other repositories are uploaded.

From a reviewed source checkout, resolve the absolute companion script and the actual installed plugin root containing .codex-plugin/release.json and plugin.json. Commands (replace NATIVE_ROOT with the actual native package root, not the target workspace):

    python tools/skill-ota/scripts/skill_update.py --native-root NATIVE_ROOT check --force
    python tools/skill-ota/scripts/skill_update.py channel stable
    python tools/skill-ota/scripts/skill_update.py channel beta
    python tools/skill-ota/scripts/skill_update.py channel dev
    python tools/skill-ota/scripts/skill_update.py --native-root NATIVE_ROOT doctor
    python tools/skill-ota/scripts/skill_update.py --native-root NATIVE_ROOT update --yes
    python tools/skill-ota/scripts/skill_update.py upstream-check

No check on normal activation by default. Explicit optional recurring-on-activation check: user enables GALE_MISSION_CENTER_OTA=1 locally and provides a reviewed companion path and native root; the agent can then call check --automatic once per session, with daily cache and seven-day repeat interval. Network failure or missing companion never blocks a task. GALE_SKILL_OFFLINE=1 or GALE_SKILL_NO_UPDATE_CHECK=1 disables network checks. /upstream-check returns NOT_CONFIGURED because there is no recorded upstream.

The companion checks the actual installed release identity, not its own checkout version. It reads GitHub's published vX.Y.Z or explicitly named prereleases and requires the exact mission-center-VERSION-frozen-package.tar.gz asset with GitHub SHA-256 digest. update stages and verifies that file only; it does not install or execute it. Stable/Beta/Dev select compatible published releases; no branch-head download. Review release notes and stop the host before applying. The separate native runtime verifies the complete frozen package, four-platform manifest, provenance and per-file checksums before any install. See [native release contract](../../docs/rust-only-release.md). Do not bypass native gate, change workspace state, or replace the current binary on generic update. Use the native install apply/register commands with unique operation IDs; for DELIVERY_UNKNOWN reconcile the original operation first. /rollback uses the native receipt-bound install rollback/register rollback, never the generic managed-directory swap. /doctor companion validates local metadata; native selector and mission-center doctor validate runtime/workspace. Never call metadata PASS full runtime PASS.

Maintainers: preserve the existing native version, SBOM and release policy. The companion does not publish a new release or alter stable packaging. When a future native release is approved, bump the existing coordinated release files and SKILL metadata together and retain this external helper; the existing formal four-platform CI gate stays mandatory. Test the companion with self-test (no network) and doctor against source root. Python is optional for this separate maintainer tool only, never a formal plugin runtime or compatibility fallback.

## 選用版本維護（預設離線）

正常任務、Hook 與正式 Rust Plugin 維持離線；不得在使用 Skill 時自行下載或執行外部工具。只有使用者明確啟用 GALE_MISSION_CENTER_OTA=1、指定已審查的 source-only OTA companion 與實際已安裝 native plugin root，且允許網路時，才可每 session 呼叫一次其 check --automatic；只提醒 UPDATE_AVAILABLE，其餘靜默。未配置 companion 時不影響工作。

明確 /update-check、/update、channel、/upstream-check 需求走獨立維護工具（來源倉庫的 tools/skill-ota/README.md），不進正式 Plugin runtime。/update 僅驗證下載 frozen package，不會安裝；安裝／註冊／復原一律走既有 Rust release/receipt 契約。/rollback 必須使用原生 receipt，未知交付先 reconcile；/doctor 分開報告 metadata、native selector、workspace 驗證。不可將維護工具當成 runtime fallback，或掃描其他 repo／任務資料。
