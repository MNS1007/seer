# Where Seer fits in a US auto claim

Research notes for the pitch. Every number carries its source URL. Labels:
- **[verified]**: we opened the page and read the sentence ourselves.
- **[search summary]**: it came from a search-result summary and we did not open the page. Which URL backs which sentence is our own inference.
- **[unverified]**: no source found, or the figure is our own estimate.

Vendor figures are the vendors' own claims.

## 1. How liability gets decided when two drivers disagree

| Step | What happens | Evidence used | Source |
|---|---|---|---|
| 1. FNOL (first notice of loss) | The policyholder reports the crash by app, phone or web. A claim is opened, and photos or video of the damage may be requested at intake. | Driver's own account and photos | Assured patent US12315020B2 describes FNOL video/photo prompts [verified, patent text] https://patents.google.com/patent/US12315020B2/en |
| 2. Adjuster assigned and investigation | The adjuster gathers the police report, recorded statements from both drivers and any witnesses, and scene and vehicle photos. Where the damage sits (front vs side) gives a quick read on who hit whom. | Police report, statements, photos | [search summary] https://www.geico.com/claims/claimsprocess/claim-investigation/ , https://www.irmi.com/articles/expert-commentary/adjusting-liability-claims , https://magazine.northeast.aaa.com/?p=162260 |
| 3. Recorded statements | Each driver gives a recorded account. Consumer-side lawyers warn that the statement mainly helps the insurer, and drivers have no obligation to give one to the other driver's insurer. | Each driver's story | [search summary] https://www.superlawyers.com/resources/insurance-coverage/should-i-give-a-recorded-statement-to-the-insurance-adjuster/ |
| 4. Liability decision | The adjuster assigns a fault percentage. The state's negligence rule decides what that percentage pays: 4 states plus DC use pure contributory negligence, 12 pure comparative, 33 modified comparative, and South Dakota slight/gross. Pure-comparative counts vary by source (12 to 13). | Everything above, plus rule-of-thumb liability tables | [search summary] MWL 50-state chart (updated 2025-04-10) https://www.mwl-law.com/wp-content/uploads/2018/02/CONTRIBUTORY-NEGLIGENCE-COMPARATIVE-FAULT-LAWS-CHART-1.pdf ; https://justia.com/injury/negligence-theory/comparative-contributory-negligence-laws-50-state-survey |
| 4a. State fault standards (example) | In Massachusetts, insurers must apply the Standards of Fault in 211 CMR 74.04 when presuming a driver is more than 50% at fault. The presumption can be rebutted with persuasive evidence. | Fixed scenario list | [search summary] https://www.mass.gov/regulations/211-CMR-74-standards-of-fault-to-be-used-by-the-board-of-appeal-on-motor-vehicle-liability-policies-and-bonds-and-insurers-in-presuming-fault-when-making-at-fault-determinations |
| 4b. Liability tools in use | Verisk Liability Navigator (formerly ISO Liability Advisor) compares a claim against the carrier's history and industry data to set comparative liability. Verisk says customers raised comparative-liability application "from 8 percent to more than 25 percent" (vendor claim). | Structured claim facts | [search summary] https://www.verisk.com/siteassets/iso-claims-partners/downloads/liability-navigator.pdf |
| 5. Reconstruction expert (rare, costly) | An expert is hired when liability is unclear or the financial exposure is large: serious injury, conflicting statements, several vehicles, or a denied claim. Clear-liability cases don't need one. Each side often hires its own. | Site visit, measurements, physics models | [search summary] https://www.brandonjbroderick.com/who-pays-accident-reconstructionist , https://www.expertinstitute.com/resources/insights/accident-reconstruction-expert-retention/ |
| 5a. Expert cost | Directory averages for accident reconstruction: about $300/hr review, $350/hr deposition, $375/hr court. Individual experts range $250 to $595/hr. The source is a referral company, so treat these as indicative. | | [search summary] https://www.expertinstitute.com/expert-witness/accident-reconstruction/?page=1 |
| 5b. Total cost of a reconstruction | We found no published total. "Days and $5k+" is **[unverified]**, our own estimate (about 15 to 20 hours at the directory rate). Don't put it on a slide as a fact. | | [unverified] |
| 6. Inter-company arbitration | When two carriers disagree on liability, they file with Arbitration Forums Inc. (AF), a not-for-profit founded by the industry in 1943 with 5,100+ member insurers and self-insureds. AF runs programmes for Auto Physical Damage, PIP, Med Pay, Property, Special Arbitration and others. | Each side's file: photos, statements, police report | [verified] https://home.arbfile.org/about-us |
| 6a. AF volume | "In 2025, members filed 1.1 million arbitration disputes and 2.3 million subrogation demands," worth close to $27B in claimed amounts. **These totals cover all lines and all dispute types, not only disputed-liability auto cases.** | | [verified] https://home.arbfile.org/about-us |
| 6b. Auto share | More than 85% of inter-company arbitration disputes involve auto collisions. This is a 2012 figure, so it may be stale. | | [search summary] https://www.claimsjournal.com/news/national/2012/01/30/199857.htm |
| 6c. Older trend | AF filings were about 400k in 2002, 497,692 in 2008, and nearly 520k (worth $2.4B+) in 2011. | | [search summary] https://www.insurancejournal.com/news/national/2009/01/22/97126.htm , https://www.claimsjournal.com/news/national/2012/01/30/199857.htm |
| 7. Subrogation | The carrier that paid recovers the money from the at-fault party's insurer, including the policyholder's deductible. Recovery depends entirely on the liability call in step 4 or 6. | Liability decision | [search summary] https://www.NJM.com/ask/what-is-subrogation-in-auto-insurance , https://www.thehartford.com/aarp/car-insurance/auto-subrogation |
| 8. Litigation | If the claim still isn't settled, it goes to court, and both sides hire reconstruction experts. | | (see step 5) |

### Scale and the "no video" gap
- In 2023 there were 6,138,359 police-reported crashes in the US. [search summary] NHTSA DOT HS 813 762 https://crashstats.nhtsa.dot.gov/Api/Public/ViewPublication/813762
- "30% of all drivers (69 million Americans) already record their trips with dash cams." The source is an online survey of 989 licensed US drivers, June 2025. [verified] https://www.autoinsurance.com/research/dash-cam-usage-report
  - Of those dashcam users, 40% had captured a crash. [search summary, same page]
  - **Caveat:** dashcam ownership is only a proxy. "No dashcam" does not mean "no video", because CCTV or a doorbell camera may have caught the crash. And a dashcam owner may not have been recording.
- Another 2025 survey reports 20% of drivers have a camera in their personal vehicle. [search summary] https://www.insurancejournal.com/news/national/2025/04/24/821060.htm
- **What we can say:** roughly 70 to 80% of drivers have no dashcam (derived from the two figures above). So in most two-car crashes, the evidence is two statements, photos and maybe a police report.
- **What we can't say:** how many claims have disputed liability. We found no public number; mark it [unverified] if asked.

## 2. Who already does what (and the narrow gap)

| Player | What it does | Covers liability? | Source |
|---|---|---|---|
| CCC Intelligent Solutions | AI estimating, total-loss prediction, reinspection and casualty AI on a SaaS platform for 100+ insurers. Adjusters stay in charge, and AI output is "traceable and auditable". | Damage and casualty, not story-vs-story liability | [search summary] https://www.cccis.com/ai , https://www.cccis.com/news-and-insights/posts/ai-powered-capabilities-to-third-party-casualty-claims |
| Tractable | Photo-to-repair estimates. **AI subrogation review flags story/damage mismatches**, e.g. "someone who claims they were rear-ended when in fact the damage to the car is more consistent with the driver hitting a tree." Sees external damage only. | Partly: checks one story against the damage pattern | [verified] https://fortune.com/2022/08/02/insurance-ai-auto-claims-tractable-american-family-subrogation |
| Snapsheet (with Clearcover) | Claims management and virtual appraisal: FNOL, photo intake, appraisal, payments "in as little as 13 minutes" (2020 claim). | No | [search summary] https://www.repairerdrivennews.com/2020/11/26/clearcover-snapsheet-partnership-ai-means-auto-claims-in-industry-leading-turnaround-time/ |
| Assured | Structured intake, 50+ data sources, aiming for "touchless, straight-through claims processing". Its site lists liability assessment as a downstream process. Press says its AI prepares liability recommendations that adjusters approve. | Recommendation from the claim file | [verified] https://www.assured.com/platform ; [search summary] https://newsweek.com/ai-data-quality-insurance-claims-decisions-12816947 |
| Verisk Liability Navigator | Comparative-liability analytics from historic claim data, plus a guided liability workflow for APD arbitration. | Yes, from structured facts | [search summary] https://www.verisk.com/siteassets/iso-claims-partners/downloads/liability-navigator.pdf , https://www.verisk.com/blog/winning-the-conversation-tools-that-help-adjusters-stay-in-control-of-apd-arbitration/ |
| BAIL (UK: DAC Beachcroft, AIS, Audatex) | Web questionnaire plus Google Maps and historic weather, giving a motor liability outcome (2019). | Yes, rules and questions | [verified] https://insurancebusinessmag.com/uk/news/technology/meet-bail-the-aidriven-motor-accident-liability-assessment-tool-172409.aspx |
| PC-Crash / NFI MC-Crash | Expert physics simulation. The Netherlands Forensic Institute runs Monte Carlo ensembles of PC-Crash to estimate impact speed. | Expert tool, not claims workflow | [search summary] https://miis.maths.ox.ac.uk/591/1/Amst116.pdf |

**The gap, stated narrowly.** Liability tools already exist (Verisk, BAIL, Assured), and Tractable checks a story against the damage. We found no public product that does all of the following:
1. takes both drivers' accounts;
2. **rolls each one forward many times from the same pre-crash scene;**
3. scores how often each account reproduces the photographed wreck;
4. says "can't tell" when the evidence doesn't separate them.

We say "we found no public product", not "first".

### Prior art and patents (Seer is not first; this is the honest list)
- **Kimbrough 2004**, SAE 2004-01-1222, "Determining the Relative Likelihoods of Competing Scenarios of Events Leading to an Accident". It uses Monte Carlo simulation to weigh the opposing parties' scenarios, which is the core statistical idea we use. [search summary] https://saemobilus.sae.org/papers/determining-relative-likelihoods-competing-scenarios-events-leading-accident-2004-01-1222
- **NFI MC-Crash**: Monte Carlo ensembles over PC-Crash, validated against controlled test crashes. [search summary] https://miis.maths.ox.ac.uk/591/1/Amst116.pdf
- **USAA US12374035B1**, "Method and system for virtual reconstruction of accidents" (filed 2021-06-30, granted 2025-07-29). Claim 1 has five parts:
  1. NLP keywords from witness testimony;
  2. a generative engine that makes an animated simulation video;
  3. a second simulation from another data source;
  4. an inconsistency-detection model that compares the two videos;
  5. an alert that a source is likely unreliable.

  **This is the closest prior art to Seer.** [verified, Google Patents summary of claim 1] https://patents.google.com/patent/US12374035B1/en
- **USAA US12284402B1**, "System and method for generating and evaluating synthetic video scenarios" (granted 2025-04-22). It uses autoencoders/GANs to make synthetic videos of alternative scenarios consistent with recorded video, and some generated scenarios get flagged as implausible. The description includes a car-crash and insurance-adjuster example. Its abstract is generic, and **we did not read the claim text.** [verified abstract] https://patents.google.com/patent/US12284402B1/en
- **Assured US12315020B2**, "Corroborative claim view interface" (granted 2025-05-27). Claim 1 has three parts:
  1. take one party's loss info;
  2. prompt the other people involved with adaptive content flows;
  3. generate fraud scores and show corroborating data to the insurer.

  The description, not the claim, mentions a simulation engine that animates the collision from user-drawn paths. [verified, claim 1 paraphrase] https://patents.google.com/patent/US12315020B2/en
- **State Farm US12315316B2**, "Systems and methods for modeling and simulation in vehicle forensics" (granted 2025-05-27, priority 2019). It describes an autonomous vehicle that uses telematics to estimate its pose through the crash and build a simulation for display. Related aspects parse witness speech into the simulation. **We did not read the claim text.** [search summary + Google Patents description] https://patents.google.com/patent/US12315316B2/en

**Read of the market:** large carriers are patenting adjacent pieces: witness-to-simulation, synthetic scenario video, and corroboration across parties. That shows demand. It also means Seer's claim is about the method and the measurement, not the idea.

**What Seer adds over this prior art**, as we pitch it:
- **A general video world model.** FastPAN2 rolls the motion forward from a photo of the real scene plus a caption, rather than reconstructing the crash from case data. The USAA '035 patent also uses a generative engine, so this point alone is not the difference.
- **Many seeds per story.** The output is a distribution, not one animation.
- **Scored against the real wreck,** with an explicit "can't tell" rule.
- **Measured on staged ground truth (CARLA).** We found no published accuracy number for story-vs-wreck from the patents or products above. MC-Crash is validated against test crashes, but for impact speed, not for choosing between stories.

## 3. Where Seer plugs in

```
FNOL ─► adjuster assigned ─► evidence: police report · recorded statements · photos · estimate (CCC/Tractable)
                                   │
                                   ▼
                     ┌───────────────────────────────┐
                     │ LIABILITY DECISION            │◄── Seer: story-vs-wreck check
                     │ (fault %, state negligence    │    (disputed, no-video claims only)
                     │  rule, liability tools)       │
                     └───────────────┬───────────────┘
              agree ◄────────────────┼──────────────► carriers disagree
                │                    │                       │
           subrogation          expert hired?          Arbitration Forums ◄── Seer exhibit
                ▲               (Seer triages)                │                 (clips + verdict)
                └─────────────── award ◄────────────────────┘
                                                              └─► litigation (experts)
```

**Adds, does not replace.**
- Seer sits at step 4, the liability decision, and only for claims where the stories conflict and there is no video.
- Its output is evidence for the adjuster, never the decision. The fault percentage stays a human call under the state's rule.
- The verdict is P(A) with an interval, plus how many replays of each story reproduce the wreck. It can come back "can't tell".

**Replaces nothing, legally.** It doesn't replace:
- the adjuster's determination;
- state fault standards (e.g. Massachusetts 211 CMR 74);
- arbitration;
- a reconstruction expert's testimony.

**Steps it feeds:**
1. **Expert triage (step 5).** If both stories reproduce the wreck equally, or neither does, Seer says "can't tell". That is the case that may need a $250 to $595/hr expert. If one story clearly wins, an expert may not be needed. *Product hypothesis; not measured.*
2. **Arbitration packet (step 6).** A self-contained exhibit: the start frame, each story's replays, the overlay on the real aftermath, and the verdict with its reasons. It is submitted alongside the photos and statements.
3. **Subrogation demand (step 7).** It gives the recovering carrier an evidence trail for why the other party is at fault.
4. **Recorded-statement review (step 3), roadmap.** Flag a statement that is physically inconsistent with the wreck while the adjuster can still ask follow-up questions.
5. **SIU / fraud triage, roadmap.** A staged-crash story that cannot produce the photographed damage. This overlaps with Tractable and the Assured patent, so position it as an extra signal.

**Steps it does not touch:** damage estimating (CCC, Mitchell, Tractable), coverage, medical/bodily injury, payments.

## 4. Open questions we could not source
- What share of auto claims have disputed liability? [unverified]
- What share of those have no video of any kind? [unverified; dashcam ownership is only a proxy]
- AF auto-only arbitration volume for 2025. The latest auto share we found is 2012. [unverified]
- Typical total cost and turnaround of a reconstruction report. [unverified]
- Whether arbitrators accept simulation exhibits, and under what AF rules. [unverified; check the AF rules page https://home.arbfile.org/training/reference-guides/arbitration-forums,-inc-rules]
