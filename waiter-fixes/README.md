# NEUAURA waiter patch

Unzip into a separate folder named waiter-fixes inside your existing project. Open the project in Antigravity and ask its agent to read waiter-fixes/ANTIGRAVITY.md and apply and verify the patch. No new clone or Docker installation is needed. The patch has not been pushed to GitHub.

The patch is based on the neuaura-one main-branch files inspected during this review. It includes code and 29 focused regression cases. Only the two small display changes for kitchen notes and management rating labels are outside the waiter and supporting backend flow.

## Local verification

- The original deterministic parser using the repository menu produced ₹690 on the supplied transcript. The reported app total was ₹780. The exact extra ₹90 in that run was not independently reproduced.
- The patched parser proposed ₹260 with a review warning. Two genuine plates remained two when there was no later correction.
- All 29 focused Python tests passed. The frontend production build passed with a bundle size warning. Patch application and reverse checks passed on the inspected version.
- A temporary SQLite-backed API test exercised capture replay, order confirmation, kitchen retrieval, feedback submission, review history, and averages. The seeded data remained separate from user data.
- A 390-pixel Chromium test checked the waiter review screen, per-line messages, feedback preview and saving. The recording test used a simulated input device and a stubbed transcription response.
- Live microphones, connected speech and language-model providers, Android and the physical wearable were not verified. The order and rating rules cover the tested examples and common phrases. Review unusual phrasing, sarcasm, ambiguous speech and word-recognition errors manually. A short guest answer is easier to classify with a selected question.
- The standalone recording consent panel is removed from the web waiter interface. A reminder remains, existing refusals stay manual, and no permission record is fabricated. Follow the restaurant's actual permission process.

Use WAITER_GUIDE.md for a training script. Avoid applying this patch to the older React/Express repository with a different directory structure.
