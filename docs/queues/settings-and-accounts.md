# Settings and accounts - open queue

The Settings page, login and accounts, the admin Users page, library sharing,
API tokens, instance-wide admin switches. Rows: one line and a pointer
(`- [ ] **what** · area · evidence · status`); claim with
`**TAKEN <date> <who>**` before starting; the landing commit deletes the row.
Where a row and its evidence disagree, the evidence wins.

## Open
- [ ] **"Everyone shares their uploads" is offered though the phone shows nothing of the server library, so a picture sent from it seems to vanish; target: as section 4.5 of the plan says, the phone shows what its account added there and says beforehand that everyone will see it** · android, server library · `docs/shared-boorus-plan.md` 4.5, `settings/parts/groups/server.js` `everyone-shares`, `SyncPush.kt` (answer `library: "server"` ignored; dropped when `eda74d6` closed the row) · **TAKEN 2026-12-23 S5-phone**
- [ ] **Anyone without an account can fill the server's memory with one large JSON body (200 MB took it from 100 to 900 MB); target: refuse bodies above a small limit with 413 before reading them, except where files arrive** · public server · `backend/app/main.py`, `docs/hosting/Caddyfile` · **TAKEN 2026-12-23 S2-server**
- [ ] **New accounts may do everything and have no storage limit, and an admin can only change that afterwards; target: what a new account starts with, beside the sign-up mode, and a limit before "Anyone" can be chosen** · accounts · `accounts/sign_up.py`, `accounts/users.py` `new_user`, `AdminSignUp.vue` · **TAKEN 2026-12-23 S2-server+S3-clients**
- [ ] **Session ids are stored readable, so a backup holds working sign-ins, admins' included; target: store their hash as API tokens do, and clear expired ones** · accounts · `models/user.py` `Session`, `accounts/auth.py` · **TAKEN 2026-12-23 S2-server**
- [ ] **Any account can put its library into everybody's gallery by sharing it; target: a share is an offer that shows nothing until accepted, existing ones counting as accepted** · sharing · `accounts/sharing.py` · **TAKEN 2026-12-23 S2-server+S3-clients**
- [ ] **Strangers can lock an admin out with wrong passwords from several networks, and known networks are forgotten at a restart; target: slow down per name instead of refusing** · accounts · `accounts/sign_in.py` `_BY_NAME`, `_known` (cc53548) · **TAKEN 2026-12-23 S2-server**
- [ ] **JSON is not compressed behind a proxy on the same machine; target: ask `called_from_this_machine()`** · serving · `web/compressed_json.py` `_is_this_computer` · **TAKEN 2026-12-23 S2-server**
- [ ] **The admin log leaves out sensitive switches: saved video cookies, booru search, moving the data folder, AI and worker settings; target: log them** · admin · `system/routes/settings.py`, `ai/routes/` · **TAKEN 2026-12-23 S2-server**
- [ ] **Leaving Settings drops unsaved changes without a word; target: ask first** · settings · `settings/SettingsView.vue` · **TAKEN 2026-12-23 S3-clients**
- [ ] **Somebody at home carries all hosting settings (143 entries, 87 before); target (owner's yes, 2026-12-23): one switch "Other people use this server" that hides the sign-up, terms, reports, server library, public booru, boorus list and storage limit settings and does not start their background loops while it is off; on by itself where any of them is in use** · settings · `frontend/src/settings/parts/groups/`, `backend/app/main.py` lifespan · **TAKEN 2026-12-23 S2-server+S3-clients**
