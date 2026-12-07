# LearnPath AI privacy policy: DRAFT for product-owner review

> **Status: draft, not published.** Prepared 2026-12-07 from the code on `feature/backend`
> (`653bfef` plus the Resend change). It is **not legal advice** and has not been reviewed by a
> lawyer. Items marked **[DECISION]** need your answer before publication. The live in-app
> notice (`#/privacy`, `src/auth-views.js`) stays as it is until you approve this text; the
> changes it would need are listed at the end. `docs/privacy.md` maps each statement to code.

---

## 1. Who we are

LearnPath AI ("LearnPath", "we") is a study planner with an AI companion, Shishpal.
The service is run by **[DECISION: name of the person or organisation responsible]**.
Privacy questions and requests: **[DECISION: contact email address]**.

## 2. What we collect

| Data | When | Why |
|---|---|---|
| Name, email address, time zone | When you register | Your account, sign-in, dates in your time zone |
| Password | When you register or change it | Sign-in. Stored only as a one-way **Argon2id hash**; we never see or store the password itself |
| Learning profile: goal, level, known topics, weekly availability, daily goal, target date | When you fill it in | To build paths and plans for you |
| What you create: courses, modules, lessons, notes, transcripts you paste or upload, quiz attempts, study sessions, study plans, progress, activity history | When you use the app | The service itself |
| Course memberships: which shared courses you joined with an invite code | When you join | Access to a tutor's course |
| Conversations with Shishpal | When you chat | So you can continue a conversation. Kept until you delete them; only your 50 most recently used conversations are kept |
| Password-reset codes | When you ask for a reset | Stored only hashed, single use, valid for 30 minutes |
| Technical logs: IP address, time, request path and status, error details | Every request to the server | Security (sign-in and sign-up limits work per IP address), keeping the service running. Logs never contain passwords, sign-in tokens, API keys or reset links (they are removed before writing) |

We do **not** collect payment data, precise location, contacts, or data from social networks.

## 3. Tutors and shared courses

- Sign-ups are always learners. The tutor role is granted only by the service operator.
- A tutor can share a course; learners join it with the course's **invite code**.
- A tutor sees **how many** learners joined, not who they are, and does **not** see members'
  notes, progress, quiz results or conversations. Each member's progress is their own.
- A tutor can make a new code (old codes stop working) or stop sharing. A learner can leave a
  course at any time; their own progress in it is kept in their account.

## 4. Who processes your data for us

| Provider | What it does | Data it handles | Location |
|---|---|---|---|
| **Render** | Runs the LearnPath server | All data in transit; technical logs | Frankfurt, Germany (EU) |
| **Neon** | Database | All stored data, and database backups | Frankfurt, Germany (EU) |
| **Cloudflare Pages** | Delivers the website files | Your IP address and browser details when you load the site (standard web-server data) | Global network |
| **Groq** | AI for paths, notes, quizzes and Shishpal | Only what a task needs: course and lesson titles, descriptions, topics, your level, goal and known topics, a transcript if there is one; for Shishpal, your message, recent messages of that conversation and a short summary of your own learning data. **Never your name, email address or password** | United States |
| **YouTube (Google)** | Video titles, lengths and captions when you import videos | The video or playlist links you import (requested by our server, not your browser) | United States |
| **Resend** *(only once real reset email is switched on)* | Sends password-reset and "password changed" emails | Your email address and the email's text, which contains a one-time reset link | **[DECISION: region chosen in Resend]** |

These providers process data on our instructions and under their own terms. Data sent to Groq,
YouTube and possibly Resend leaves the EU. **[DECISION/legal: transfer basis, e.g. the
providers' standard contractual clauses.]**

## 5. What we don't do

No advertising. No selling or renting of data. No tracking cookies. No analytics scripts:
Cloudflare Web Analytics is **off**, and the site's security policy only lets the browser
contact the site itself and the LearnPath server. Fonts are bundled, not loaded from Google.
The sign-in token is kept in your browser tab's session storage until you log out or close the
tab. The standalone demo stores its sample workspace only in your browser.

## 6. AI

AI replies and generated content can be wrong; check important facts. Your content is sent to
the AI provider only when you ask for an AI feature (generating a path, notes or a quiz, or
chatting with Shishpal). **[DECISION/legal: confirm Groq's data-retention and training terms for
the account in use, and state them here.]**

## 7. How long we keep data

| Data | Kept |
|---|---|
| Your account and everything in it | Until you delete it (Settings → Delete my account). Deletion removes it from the live database immediately |
| Shishpal conversations | Until you delete them; beyond your 50 most recent, older ones are deleted automatically |
| Reset codes | Useless after 30 minutes or one use; deleted with the account |
| Server logs | On the hosting provider's schedule: **[DECISION: confirm Render's log retention for the plan in use]** |
| Database backups | Deleted data can remain in backups until they expire: Neon's point-in-time restore window **[DECISION: confirm for the plan]**, and manual backup branches until they are deleted. **[DECISION: a maximum age for manual backup branches, e.g. 30 days]** |

## 8. Your choices and rights

- **Download your data:** Settings → Download my data (a JSON file of everything stored for your
  account, including conversations and course memberships).
- **Correct your data:** edit your profile, courses and notes in the app.
- **Delete conversations:** one or all, on the Shishpal page.
- **Delete your account:** Settings → Delete my account. Cannot be undone.
- **Leave a shared course** at any time.
- Other requests (for example objection or restriction, where your law gives you those rights):
  write to the contact address above. **[DECISION/legal: response time; which laws you
  address, e.g. GDPR for EU users, India's DPDP Act 2023]**

## 9. Security

Passwords are hashed with Argon2id. All traffic uses HTTPS. Sign-in tokens expire, and changing
or resetting your password signs out every other session. Sign-in, sign-up, reset and
invite-code attempts are rate-limited. Secrets are kept only in the hosting provider's settings.
No system is perfectly secure; if a breach affects you, we will tell you **[DECISION/legal:
how and how quickly]**.

## 10. Children

**[DECISION: minimum age, e.g. "LearnPath is not intended for children under 13" (or 16 in parts
of the EU, 18 under India's DPDP Act without verifiable parental consent).]**

## 11. Changes

We will update this page and its date when what we collect or who processes it changes.
Last updated: **[DECISION: publication date]**.

---

## For the product owner: what must happen before publishing

1. Fill every **[DECISION]** above (responsible party, contact, retention, ages, Resend region,
   legal wording) and have it legally reviewed before a public launch.
2. **Before setting `EMAIL_PROVIDER=resend` on Render**, add Resend to the in-app notice's
   "Where it is kept" section (it is not mentioned there today).
3. Add the tutor-sharing paragraph (§3 above) to the in-app notice: today it mentions shared
   courses only in the deletion note.
4. Decide whether the in-app notice links to this full policy or replaces its text.
5. Keep Cloudflare Web Analytics **off** for both Pages projects (`learnpath-ai`, `learnpathai`);
   if it is ever turned on, §5 and the in-app notice must change.
