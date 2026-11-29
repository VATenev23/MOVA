# 0004: Where MOVA runs online (D5)

**Status:** proposal, needs a decision from both of us today · **Issue:** #27 (was due 18 Nov) · **Date:** 24 Nov 2026 · **Drafted by:** Valeri

The brief needs MOVA **online before and during the tournament** (registration 27 Nov, tournament 4–6 Dec), with test accounts. `deploy/README.md` is ready. It needs **one Linux server: Ubuntu 24.04, 2 vCPU, 4 GB RAM, ~20 GB disk, ports 22/80/443**. A worker on the server as well wants a bit more CPU and RAM.

Nobody on the team buys anything without agreeing first (AGENTS.md). Every option below that needs a card needs an adult to create the account.

## What's available (checked 24 Nov 2026)

| Option | Cost | Fits? | Catch |
|---|---|---|---|
| **A. Oracle Cloud "Always Free"**, Ampere A1 (ARM) | €0, for the life of the account | **Yes:** 2 OCPU + 12 GB RAM continuously, 200 GB disk in total, 10 TB/month out | Sign-up needs a phone and a **credit card** (not charged unless upgraded). "Out of host capacity" can happen in a region. **Idle instances may be reclaimed** (95th-percentile CPU, network and, for A1, memory all under 20 % over 7 days) |
| **B. Azure for Students** | $100 credit for 12 months, no card | Credit would cover a 2 vCPU / 4 GB VM for the tournament | **We're not eligible:** you must affirm you're **18+** and a **full-time student at a degree-granting institution** (university), verified by its email |
| **C. A small paid VPS**, e.g. Hetzner 2 vCPU / 4 GB | about **€5–7 / month** (third-party listings, Apr–Sep 2026; check the live price, VAT and IPv4 extra) | Yes | Someone pays; needs a card. The cheapest reliable choice |
| **D. A server from the school** | €0 | If it has a public IP and ports 80/443 | Depends on the school's IT and timing: ask Росица Бъндева today |
| ~~DigitalOcean via the GitHub Student Pack~~ | — | — | **Gone:** DigitalOcean left the pack, and its credits expired on 1 Aug 2026 |
| **E. Vercel** (Valeri has an account; checked 29 Nov) | Hobby: free | **Only the website.** Hosting the static site (`npm run build`) is easy | Vercel runs short serverless functions (Hobby: up to 300 s each, request bodies around 4.5 MB). It has **no permanent disk and no long-running processes**. The API keeps job inputs and results on disk, and the database would have to be Neon via the Marketplace (Vercel Postgres no longer exists). Moving the API there means rewriting storage and the deploy, about a day of risky change in shared code before the tournament. A Vercel-hosted site would **still need a server** for the API and the database |

**Our software runs on ARM (A):**
- SUMO 1.28.0 has `manylinux aarch64` wheels on PyPI (checked).
- The images we use (`python`, `postgres:17-alpine`, `caddy`, `node` for the build) are multi-architecture.
- Still, the first `docker compose up --build` on the server is the real test.

## Recommendation

1. **Ask the supervisor today** (Росица Бъндева) two things. Can the school give us a server (D)? If not, is she, or a parent, willing to create the Oracle account (A)? An adult's card is used only for verification and isn't charged on Always Free.
2. **Go with A (Oracle Always Free)** unless the school offers D quickly. It's free, it's bigger than we need (12 GB RAM leaves room for a worker on the server), and it lasts beyond the tournament.
   - Pick a European home region (e.g. Frankfurt). If it reports "out of host capacity", try again later or pick another region **at sign-up**, because the home region can't be changed.
   - **Against the idle reclaim:** deploy as late as is safe (26–27 Nov), check the server every day until 6 Dec, and keep the nightly backups (`deploy/backup.sh`) copied off the server so a reclaimed server can be rebuilt in an hour.
3. **Fallback C** (about €5–7) if A fails, e.g. the card is refused or there's no capacity. It's a family/supervisor decision, since it costs money.
4. **Whatever we choose**, the local fallback in `docs/competition/demo.md` stays ready on both laptops.
5. **Vercel doesn't replace the server.** It could serve the website in front of the server's API, but that adds a second place that can break, for no gain at the tournament. One server with `deploy/` is simpler.

## What happens after the decision (same day)

1. Create the server: Ubuntu 24.04. For A: shape `VM.Standard.A1.Flex`, 2 OCPU / 12 GB, a 50 GB boot volume, and an SSH key (never a password). Open ports 22, 80 and 443 in the security list **and** in the Ubuntu firewall (Oracle's Ubuntu images block them by default).
2. Address: `<IP>.sslip.io` (no domain needed; Let's Encrypt issues a certificate for it).
3. Follow `deploy/README.md`: `docker compose … up -d --build`, then register the region, create test accounts with `deploy/test-accounts.sh`, and start a worker.
4. Check from another network (#35): log in, run C2, open a share link.
5. Put the URL in the documentation and the leaflet (#37, #36) and **register** (#39).

## Sources

- Azure for Students: https://azure.microsoft.com/en-us/free/students/, https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/
- Oracle Always Free: https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm, https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm
- DigitalOcean leaving the Student Pack: https://github.com/orgs/community/discussions/201240
- Hetzner prices (third-party, check live): https://betterstack.com/community/guides/web-servers/hetzner-cloud-review/, https://kuberns.com/blogs/hetzner-cloud-pricing/
- SUMO wheels: https://pypi.org/project/eclipse-sumo/1.28.0/#files
- Vercel limits: https://vercel.com/docs/functions/limitations, https://vercel.com/docs/plans/hobby; Postgres on Vercel: https://vercel.com/docs/storage/vercel-postgres, https://neon.com/faqs/free-plan-limits-and-quotas
