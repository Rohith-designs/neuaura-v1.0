# NEUAURA waiter update

Work inside the existing NEUAURA application. The target version is Rohith-designs/neuaura-one with frontend/src/waiter/WaiterApp.tsx and backend/app/ai/extraction/engine.py. This is a targeted update. Preserve the user's existing changes, current technology stack, translations, login and microphone integration. Keep everything local. No Docker requirement, pushes, deployments or production data changes.

## Apply the code

1. Inspect the workspace, current changes and the sibling file neuaura-waiter.patch. From the project root run git apply --check with the actual path to that patch. If the check passes, use git apply on that same path. If it fails, check git apply --reverse --check for an already applied update. For a different local version, adapt the changes to the equivalent components by hand. Never overwrite local edits, force the patch, reset Git, delete the database or install a second copy of the app.
2. Verify two additive database tables, order_capture_receipts and feedback_scoring. The referenced FastAPI application uses SQLAlchemy metadata.create_all at startup. If the local deployment uses managed schema migrations, generate an additive migration using that project's conventions. Use a temporary demo database for the checks.
3. Run the focused backend test file tests/test_waiter_recap_and_feedback.py from backend using the project's Python environment. Run npm run build at the project root, followed by available regression tests. Restart the local app and test the waiter, kitchen and feedback list. Preserve the existing startup process.
4. Report files changed, tests actually executed, remaining failures and whether real speech was tested. Do not treat a prerecorded transcript as verification of the live speech provider.

## Acceptance tests

### Repeated speech and corrections

Process this complete utterance in one capture.

> Tell me sir, do you need anything? We need one idli, okay, one more idli and masala dosa, one masala dosa, thank you. Is there anything else you need, sir? And add a lassi, preferably sweet. Okay, thank you sir. Finally, I'm telling you, one idli, one masala dosa, and one sweet lassi.

Use the last explicit full read-back as a proposed draft. Expect one plate of Idli (2 pcs) ₹60, one Masala Dosa ₹110 and one Sweet Lassi ₹90. Total ₹260. The phrase “one more idli” conflicts with the ending. Show the conflict so the waiter can verify with the customer. Do not send until reviewed and explicitly confirmed. If two idli plates are actually wanted, the waiter must be able to change the total to ₹320. Keep previously submitted tickets untouched.

For “one idli, one more idli” without a correction, expect two plates. A repeated server request for one capture should not add more items. Keep a separate ID for a new recording. Verify that speech recognition preview, final transcript, translation, retry and read-back playback do not process the same order multiple times.

### Dish-specific instructions

Speak “one masala dosa, less onions, extra lemon.” Both instructions should appear in its editable customization message and survive read-back, confirmation, kitchen display and printing. A supported chip such as No onions stays distinct from Less onions. Verify separate portions, manual edits, Hindi and Telugu equivalents, and a previous plain dosa followed by a customized one. Free-text requests must not create unverified prices. Test new phrases against the real speech provider on the target device. Extend the local patterns if needed.

### Feedback

Use the waiter interview guide in this folder. Check short answers with a selected question and a longer mixed interview in automatic mode. Separate interviewer prompts from guest evidence. A direct guest rating wins over an inferred rating. In the absence of a clear overall score, show an explicitly labelled estimate from meaningful comments and leave unclear answers unrated. Keep the original answers, categories and scores in storage. Do not include estimates in customer rating averages. Feedback cannot create an order.

Show the voice recording indicator and a short reminder to ask first, without a separate customer consent panel. Retain manual entry and respect existing refusals. Never set a session to GRANTED merely by opening the screen. Test that tapping the mic starts capture without the previous separate approval control on a fresh demo session. No background recording.

### Live check on the laptop

Verify browser microphone permission and audio upload, actual STT results in Telugu, Hindi and English, a second recording, and a network retry. Use synthetic scripts or a consenting team member. If the application runs a connected model, verify its output separately. Inspect whether any newly reproduced discrepancy appears before extraction, in the extraction response, or during rendering. Do not log customer audio or credentials.
