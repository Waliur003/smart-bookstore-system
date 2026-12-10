# UC-1 update to the SRS and the Phase II design report

This update records how UC-1, biometric login, was finally implemented, together with the account rules that changed with it. It amends two reports:

- [Report 1, the Software Requirements Specification](TEAM_Y_SBS.pdf) (SRS), version 1.0 of October 26, 2026.
- [Report 2, the Phase II design report](TEAM_Y_SBS_PhaseII.pdf).

The PDFs stay as they were submitted. Where they disagree with this page about UC-1 enrollment, sign-in, deposits, suspension or reinstatement, this page describes the code.

## Revision history entry

| Date | Version | Description | Author |
|---|---|---|---|
| 10-Dec-2026 | 1.1 | UC-1 as built: live face or voice enrollment at sign-up, duplicate checks, staff accounts created in the app, staff deposits, an overspend warning in the cart, sign-in blocked while suspended, a choice of 1 or 2 warnings removed on reinstatement, demo login limited to seed accounts, and the classifier evaluation. | Team Y |

## Summary of changes

| Topic | What the reports say | What the system does now |
|---|---|---|
| Enrollment | SRS UC-1 assumes an enrolled sample already exists. Phase II has no enrollment flow. | Visitors sign up at `/register` with a name and one live face photo or voice clip. They then sign in with that method. |
| Duplicate people | Not covered. | A face or voice that already matches an enrolled account cannot register again, as a customer or as staff. |
| Staff accounts | Not covered. | A signed-in SU creates other SU accounts from the Staff Dashboard (`POST /admin/staff`), enrolling the new staff member's own face or voice. |
| Deposits | Not covered. New accounts would have no way to get money. | New customers start at $0.00. Staff add funds to a customer's account from the dashboard. Customers can also add simulated funds on their account page. |
| Overspending | A $1 fine and suspension, with no warning beforehand. | The cart warns before checkout, showing the fine and the resulting negative balance. The order still goes through if the customer confirms. |
| Suspended at sign-in | Sign-in succeeds and the account is browse-only. | A suspended account or one with a negative balance cannot sign in, and an open session is signed out. |
| Reinstatement | Staff restore full privileges at their discretion. | Staff must choose to remove 1 or 2 warnings, never going below 0. A negative balance also needs a deposit that leaves the balance positive. |
| Demo login | Not covered. Phase II §4.1 allows demo login on localhost when enabled. | Demo login works only for the three seed accounts (`rc1`, `vip1`, `su1`), only on localhost, and only with `DEMO_MODE=1`. |
| Classifier | YOLO-based face classifier or an audio classifier. The model is a design-phase decision. | Pretrained face and voice embeddings, matched to the closest enrolled account within a threshold. A trained classifier was tested and rejected; see [biometric-matching.md](../biometric-matching.md). |

## Part A: Amendments to the SRS (Report 1)

### §1.3 Definitions

Replace the YOLO entry, and add three terms:

| Term | Meaning |
|---|---|
| Embedding | A list of numbers that a pretrained network computes from a face photo (128 numbers) or a voice clip (256 numbers). Samples of the same person give nearby embeddings. |
| Enrollment | Saving one face or voice sample, and its embedding, when an account is created. |
| Warning | One blocked comment (UC-7). Three warnings suspend a registered customer or demote a VIP. |
| YOLO | "You Only Look Once", an object-detection model family. The brief suggests it for face login. It was evaluated and not used; see §2.2. |

### §2.1 Use-case model survey

- **Visitor (VS).** Add: a visitor can create a registered customer account by enrolling a face or voice (UC-1, alternative flow "Sign up").
- **Registered Customer (RC).** A new RC starts with a $0.00 balance. Money arrives through a staff deposit or a simulated deposit on the account page.
- **Super-User (SU).** Add: creates other SU accounts, adds funds to customer accounts, and reinstates suspended accounts. The seeded SU account signs in through demo login, so the first staff member can get in.
- **Use case 2, Biometric / Account Login.** Change to: face or voice authentication against enrolled samples, plus sign-up with enrollment (VS, RC, VC, SU).
- **Use case 6, Manage Inventory & Moderate Content.** Add: create staff accounts and add customer funds (SU).

### §2.2 Assumptions and dependencies

Replace the biometric assumption with:

> Biometric login uses pretrained open-source networks. The face network is dlib's ResNet through `face_recognition`, and the voice network is the GE2E speaker encoder through `resemblyzer`. Neither needs a paid API or a network connection after installation. Voice clips are converted with the free `ffmpeg` tool. The team tested whether a classifier trained on the stored embeddings, or a YOLO pipeline, would work better. It would not; the reasons are in [biometric-matching.md](../biometric-matching.md).

Saving enrollment samples as local files is consistent with the brief's note that local text files are adequate. The note removes the need for a database; it does not forbid keeping data. The brief's "train and classify" wording assumes the samples are kept.

### §3.1 UC-1: Biometric / Account Login (replaces the SRS text)

- **Actors:** VS (signs up or signs in), RC, VC, SU.
- **Brief description:** A person signs in with a live face photo or voice clip instead of a password. A visitor without an account can create one by enrolling a face or voice.
- **Preconditions for sign-in:** The account exists, is enrolled with the chosen method, is not suspended, and does not have a negative balance.
- **Basic flow (sign-in):**
  1. The person opens Sign in and chooses Face or Voice.
  2. The browser captures a live sample. For a face, the person turns on the camera and takes a photo. For a voice, they record about four seconds of speech.
  3. The system computes the sample's embedding and finds the closest enrolled account of that method. A face must be within a Euclidean distance of 0.47, and a voice must have a cosine similarity above 0.78.
  4. On a match, the system starts a session with that account's role (RC, VC or SU). The live sample is discarded and never written to disk.
- **Alternative flow, Sign up:**
  1. A visitor opens Create an account, which is always linked from the sign-in page.
  2. They enter a name of 1 to 80 characters and choose Face or Voice.
  3. The browser captures one live sample, as in sign-in.
  4. The system checks that the sample is usable. A photo must show exactly one main face, and a clip must contain at least 1.5 seconds of speech after silence is removed.
  5. The system checks that the face or voice does not match an existing account.
  6. It creates an active RC with a $0.00 balance and no warnings, enrolled with that one method.
  7. It saves the sample and its embedding, and records "New customer signed up" in the activity log.
  8. The visitor is sent to Sign in to sign in with the method they enrolled.
- **Alternative flow, Already registered:** If the face or voice matches an enrolled account, sign-up is refused with "This face or voice is already registered." Nothing is saved. Accounts of every role and status are compared, suspended ones included.
- **Alternative flow, Unusable sample:** If the photo has no clear single face, or the clip is too short or cannot be decoded, the system asks for a new sample. Nothing is saved.
- **Alternative flow, No match or low confidence:** Sign-in is denied and the person may retry. Each account enrolls one method, so there is no second biometric to fall back on. Demo login is a development aid, not a fallback (see the demo-login flow below).
- **Alternative flow, Suspended or negative balance:** Sign-in is denied with a message telling the person to contact store staff. This replaces the SRS's browse-only session. A person who is signed in when their account is suspended, or whose balance goes negative, is signed out on their next request.
- **Alternative flow, Model unavailable:** If the biometric libraries or `ffmpeg` are missing, sign-in and sign-up fail closed and say why.
- **Alternative flow, Staff creates a staff account:** See UC-9.
- **Alternative flow, Demo login (development only):** With `DEMO_MODE=1` and a request from the same computer, the sign-in page also lists the three seed accounts. These are Alex Customer (`rc1`), Taylor VIP (`vip1`) and Jordan Staff (`su1`), and they can be chosen without a sample. Every other account is refused, including accounts created through sign-up or by staff. Demo mode also lets the capture widget accept an uploaded file for testing.
- **Postconditions:** After sign-in, the session carries the account's role. After sign-up, the account and its enrollment exist, and an audit entry records the sign-up.

### §3.1 UC-3: Purchase & Manage Account Balance

- **Brief description.** Add: new accounts start at $0.00. Funds come from staff deposits (UC-9) or the customer's own simulated deposit on the account page, of $0.01 to $10,000.00 at a time.
- **Alternative flow, Overspend.** Replace with: when the order total is more than the balance, the cart shows a warning before checkout. The warning gives:
  - the current balance
  - the $1.00 fine
  - the negative balance that will result
  - the fact that the account will be suspended and signed out until staff add funds
  - a link to add funds first

  The button reads "Place order anyway". If the customer confirms, the order completes, the fine is charged and the customer is signed out.
- **Alternative flow, Negative balance.** Replace "browse-only" with: the customer cannot sign in until staff reinstate the account with a deposit (UC-9).

### §3.1 UC-7: Rate & Comment on Books

Escalation follows requirement 7 of the brief, as recorded in [review-moderation-verification.md](../review-moderation-verification.md):

- Each blocked comment is one warning.
- A third warning suspends an RC.
- A third warning demotes a VC to an active RC. The demoted customer keeps all three warnings, and their next blocked comment suspends them.

A customer suspended by a review is signed out immediately.

### §3.1 UC-9: Manage Inventory & Moderate Content (SU)

Replace step 3 and add steps 4 and 5:

3. **Reinstate a suspended account.** The dashboard lists customers who are suspended or have a negative balance.
   - **Warnings.** If the account has warnings, staff must pick "Remove 1 warning" or "Remove 2 warnings". Neither is preselected. Each option shows the count before and after, and what that means; for example, "One more blocked comment would suspend them again." The count never goes below 0. Accounts without warnings are not offered the choice.
   - **Negative balance.** Staff must record a deposit in whole cents that leaves the balance above $0.00.
   - **Result.** The account becomes active. The audit entry records the deposit and the number of warnings removed.
   - **Other accounts.** Reinstate refuses accounts that are not held. A VIP demoted by warnings is never held, so it never goes through reinstatement.
4. **Add funds.** Under Customer balances, staff add 1 to 1,000,000 cents ($10,000.00) to any customer account. Accounts with a negative balance must use Reinstate instead. The activity log shows "Added funds" with the amount.
5. **Add a staff account.** Add staff account opens a form with a name and the same live capture widget as sign-up. Staff capture the new staff member's own face or voice, not their own. Here is what happens:
   - The system creates an active SU, enrolled with that method.
   - It runs the same usability and duplicate checks as sign-up.
   - The activity log shows "Added a staff account" with the creating staff member's ID.
   - The Staff accounts list shows each staff member and how they sign in.

   There is no command-line way to create staff.

### §3.2 Supplementary requirements

- **Performance:**
  - A face sign-in takes well under a second on a laptop CPU once the model is loaded.
  - The first voice sign-in after the server starts takes about 11 seconds, while the voice model loads; later ones take a few seconds.
- **Security:** Replace the first sentence with:

  > The sample given at enrollment is kept as a local file in `data/biometrics/`, with its embedding, so later sign-ins can be compared against it. Samples given at sign-in are compared in memory and discarded. The biometric folder is excluded from version control. Uploaded files are limited to 6 MB.

  Every staff deposit, reinstatement, staff account creation and sign-up is recorded in the activity log.
- **Reliability:**
  - A failed or low-confidence match still fails closed.
  - Duplicate checks run again inside the saving transaction, so two simultaneous sign-ups with the same face or voice cannot both succeed.
  - If saving the account fails, the saved sample is deleted.
- **Usability:**
  - The capture widget explains each step, shows a preview, and lets the person retake the sample before submitting.
  - It names the problem when the camera or microphone is blocked, missing or in use.
  - Browsers allow capture only on a secure page, which includes `http://localhost`. The demo runs in Chrome, which records voice as webm. Safari's mp4 recordings are also accepted.

### §4.2 Open issues

- **Resolved: biometric model choice.** The app uses pretrained embedding networks; see [biometric-matching.md](../biometric-matching.md).
- **New open issue:** the server does not check that a sample came from a live person. A crafted upload sent outside the page could still be accepted, so the prototype is not suitable for real identity verification.

## Part B: Amendments to the Phase II design report (Report 2)

### §2 Use-case scenarios

**UC-1: Biometric / Account Login**
- **Normal scenario:** An enrolled user selects face or voice, captures a live sample and receives a session for their role. A visitor without an account signs up by entering a name and capturing one face photo or voice clip. A $0.00 customer account is created, and the visitor then signs in with that method.
- **Exceptional scenarios:**
  - Low confidence or no match: deny and offer a retry.
  - Suspended account or negative balance: deny sign-in.
  - Face or voice already registered: refuse sign-up.
  - Unusable sample: ask for another.
  - Model unavailable: deny.
  - Demo login for any account other than a seed account, or when not on localhost with demo mode on: refuse with HTTP 403.

The Petri net gains a sign-up branch, with these transitions:
1. From the request place, a valid, unregistered sample leads to "account created".
2. A duplicate or unusable sample leads to "sign-up refused".
3. The suspended-account transition now leads to "sign-in denied" instead of to a session.

**UC-3: Purchase & Manage Account Balance.** Add these exceptional scenarios:
- Overspend: before checkout, warn the customer of the fine and the suspension. If they confirm, complete the order, deduct the $1 fine, suspend the account and sign them out.

**UC-9: Manage Inventory & Moderate Content.** Replace the normal scenario with:
- Staff add or edit books, maintain the taboo list, add funds to customer accounts, create staff accounts, or reinstate a suspended account by choosing 1 or 2 warnings to remove and recording any deposit that is needed.
- Every change is audited.

Add these exceptional scenarios:
- Reinstating an account that is not held: reject.
- No warning choice when the account has warnings: reject.
- A deposit that leaves the balance at or below $0.00: reject.
- Add funds to a negative balance: reject and point to Reinstate.
- New staff face or voice already registered: reject.

### §3 Entity–relationship design

- **Account** gains `enrolled`, a pair of true/false flags (`face`, `voice`) recording which method the account enrolled. An account created in the app has exactly one of them set, and the repository rejects other shapes.
- **Biometric** is stored as files, one pair per enrolled account:
  - `<account_id>.jpg` or `<account_id>.wav`, holding the sample
  - `<account_id>.<kind>.json`, holding `account_id`, `kind`, `model`, `vector` and `created_at`

  The account ID is the foreign key. Files are never overwritten.
- **Audit** records may now have a null `staff_id` (for a sign-up) and optional `amount_cents` and `warnings_removed` fields. New actions are `register`, `create_staff` and `add_funds`.

### §4.1 Application and authentication (`app/__init__.py`, `biometrics.py`)

| Method | Input | Output | Pseudocode |
|---|---|---|---|
| `load_user` (replaces) | request, session | request user and data, or HTTP 400 | Read repository; find session account; if the balance is negative or the status is suspended, clear the session and explain why; create CSRF token if absent; reject write requests with an invalid token. |
| `login` (replaces) | request, biometric sample or demo account | login page or redirect | On GET, render login with the seed accounts if demo mode is on. On POST with demo, require demo mode, a localhost request and a seed account ID, otherwise 403. With face or voice, recognize the sample. If matched, deny a negative balance and then a suspended status; otherwise reset the session and assign the account and CSRF token. Else deny login. |
| `register` (new) | visitor, name, method, sample | sign-up page or redirect to login | Redirect a signed-in user to the catalog. On POST, call `register_visitor`; on success flash "Account created" and redirect to login. On error, re-render the form with the name and method kept (HTTP 400). |
| `add_staff` (new) | active SU, name, method, sample | redirect to dashboard | Call `create_staff`; flash success or the error; redirect to the dashboard. |
| `embed` (new) | kind, raw bytes | embedding or null | Face: decode, apply EXIF rotation, re-encode as JPEG. Ignore faces under 25% of the largest face's area, reject two similar faces, and embed the main face. Voice: convert with ffmpeg to 16 kHz mono WAV, trim silence, and require 1.5 s of speech before embedding. |
| `save_enrollment` (new) | account ID, kind, sample, embedding | file paths | Validate the account ID; refuse to overwrite; write the normalized sample and the embedding JSON atomically. |
| `best_match` (new) | kind, embedding, accounts | account ID or null | Compare with each enrolled account's embedding; return the closest within the threshold. |
| `recognize` (replaces) | kind, live bytes, accounts | account ID, null or unavailable error | `embed` the live sample, then `best_match`. The sample is never saved. |

### §4.2 Catalog, cart and account routes

- **`cart`:** if the total is more than the balance, show the overspend warning with the fine, the resulting balance and the suspension, plus "Place order anyway".
- **`checkout`:** after an order that leaves a negative balance, sign the customer out and explain the fine.
- **`review`:** when a blocked comment suspends the author, sign them out.
- **`admin` (GET):** also lists held accounts, customer balances and staff accounts.

### §4.3 Business services (`app/services.py`)

| Method | Input | Output | Pseudocode |
|---|---|---|---|
| `create_enrolled_account` (new) | repository, name, role, kind, sample, creator | account or error | Validate the name (1–80 characters after collapsing spaces), the role (RC or SU), the method and the sample. Embed the sample and reject unusable samples and duplicates. Save the enrollment, then commit in a transaction that: checks the creator is an active SU if there is one; repeats the duplicate check; appends an active $0.00 account; and appends a `register` or `create_staff` audit record. Delete the enrollment if the commit fails. |
| `register_visitor` (new) | repository, name, kind, sample | account or error | `create_enrolled_account` with role RC and no creator. |
| `create_staff` (new) | repository, staff ID, name, kind, sample | account or error | Require an active SU before touching the sample; then `create_enrolled_account` with role SU and that creator. |
| `deposit_cents` (new) | value | cents or error | Accept a whole number of cents from 1 to 1,000,000. |
| `submit_review` (replaces the escalation sentence) | | | Increment the warning count only for a blocked comment. At more than two warnings, suspend an RC or demote a VC to RC. |
| `admin_action` (replaces) | repository, staff ID, action, data | target ID or error | In a transaction, require an active SU. Book, taboo and cover actions are unchanged. **reinstate:** reject accounts that are not held; if warnings exist, require a choice of 1 or 2 and remove that many, stopping at 0; if the balance is negative, require a deposit leaving it positive; set active. **add_funds:** reject staff targets and negative balances; add the deposit. Append an audit record with any amount and warnings removed. |

### §4.5 Data storage (`app/repository.py`, `seed.py`)

- **`Repository.commit`:** writes through `write_atomic`, which writes a temporary file in the same folder, flushes it to disk, replaces the original, and removes the temporary file on failure.
- **`Repository._validate`:** also requires each account's `enrolled` field to hold exactly the `face` and `voice` flags.
- **`seed`:** creates the three demo accounts listed in `SEED_IDS`, which are the only accounts demo login accepts. An existing store gains the `enrolled` flags and the deposit policy on startup.

### §5 System screens

The prototype screens gain the following:
- A Create an account page.
- The live capture widget on the sign-in and sign-up pages.
- The cart's overspend warning.
- On the Staff Dashboard: the warning choice on held accounts, the Customer balances and Staff accounts lists, and the Add staff account dialog.

## Verification

Run `python -m pytest -q` in the project's virtual environment; all 325 tests pass. The UC-1 tests use stand-in embeddings, so they run without the biometric libraries.

| Test file | What it covers |
|---|---|
| `tests/test_register.py` | Sign-up flow, validation, duplicate faces and voices, the audit entry, and cleanup when saving fails |
| `tests/test_biometrics.py` | Sample handling, thresholds, the largest-face rule, storage, no overwrites, and missing libraries |
| `tests/test_staff.py` | Staff-only access, enrolling the new staff member, duplicate checks, the dashboard dialog and the activity log |
| `tests/test_funds.py` | Staff deposits, deposit limits, the cart overspend warning, the fine and sign-out |
| `tests/test_suspension.py` | Denied sign-in, sign-out of open sessions, removing 1 or 2 warnings, demoted VIPs and the log |
| `tests/test_demo_login.py` | Demo login limited to seed accounts, localhost and `DEMO_MODE` |
| `tests/test_capture.py` | Capture widget markup, and upload offered only in demo mode |
| `tests/test_repository.py` | Atomic writes and rejection of invalid store changes |

The real models were also checked by hand:
- The same person scored a face distance of 0.320 and a voice similarity of 0.956, and was accepted.
- A different person scored 0.834 and 0.572, and was rejected.
- Chrome on `localhost`, with simulated camera and microphone devices, completed sign-up, sign-in and staff creation from the dashboard.

## Known limitations

- There is no server-side liveness check (§4.2).
- A face enrollment cannot be compared with a voice enrollment, so one person could hold one face account and one voice account.
- Customer deposits on the account page are not written to the activity log. Staff deposits are.
