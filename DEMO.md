# Sharing the Static Demo Showcase

This project includes a zero-backend, read-only **Demo Showcase** mode (`NEXT_PUBLIC_DEMO_MODE=true`) powered by deterministic synthetic multi-broker data (Robinhood + Charles Schwab). Friends can browse every screen — **Portfolio Dashboard**, **Ticker Analysis & Charts**, **Opportunities & Signals**, **Trading Desk (with Quote & Order Preview)**, **Order History**, and **Settings** — without creating an account, configuring API keys, or connecting a brokerage.

> **Privacy & Safety**: No backend server runs in demo mode, and zero real holdings, `secrets.json`, or broker credentials are included in the bundle.

---

## 1. Preview Locally (No Backend Needed)

```bash
cd frontend
npm run dev:demo
```

Open `http://localhost:3002` — you will land directly on the Portfolio dashboard with the **Demo Showcase** banner active.

To verify the exact static bundle that gets deployed:

```bash
cd frontend
npm run build:demo
npx serve out -l 4173
```

---

## 2. Deploy to Vercel (Recommended — Free, Always-On, 2 Minutes)

1. Push your repository to GitHub (when you're ready) and import it in [Vercel](https://vercel.com/new).
2. Configure the project settings:
   - **Root Directory**: `frontend`
   - **Framework Preset**: Next.js
   - **Build Command**: `npm run build`
   - **Output Directory**: `out`
3. Add one Environment Variable:
   - `NEXT_PUBLIC_DEMO_MODE` = `true`
4. Click **Deploy**.

Vercel will give you a permanent HTTPS URL (e.g. `https://portfolio-tracker-demo.vercel.app`) that friends can open immediately.

---

## 3. Deploy to GitHub Pages (Free, Always-On)

A GitHub Actions workflow is already included at `.github/workflows/deploy-demo.yml`.

1. In your GitHub repo, go to **Settings → Pages** and set **Source** to **GitHub Actions**.
2. Go to **Actions → Deploy Demo Showcase (GitHub Pages)** and click **Run workflow**.
3. Once complete, GitHub Pages prints the public URL (`https://<username>.github.io/<repo-name>/`).
   - If you use a custom domain on GitHub Pages, enter `/` in the workflow's `base_path` input.
