# InvestWise AI — 5-Minute Video Script

**Video file:** `InvestWiseAI_5min_Demo.mp4` (1280×720, 24 fps, 5:00, ~4.8 MB)  
**Voiceover:** Microsoft Zira (simplified English)  
**Structure:** Product story and live walkthrough for the first 4:30, technology and architecture in the final 30 seconds.

| Time | Section | Visual |
|---|---|---|
| 0:00–0:17 | Introduction | Title slide |
| 0:17–0:51 | The problem | Problem & Why Agents Help slide |
| 0:51–1:29 | Solution and Render deployment | Live login page |
| 1:29–1:52 | Dashboard | Live dashboard screenshot |
| 1:52–2:12 | Portfolio | Live portfolio screenshot |
| 2:12–2:28 | Broker import and consolidation | Consolidated portfolio screenshot |
| 2:28–2:53 | Financial health and modules | Financial Health dashboard screenshot |
| 2:53–3:33 | Advisory chat and AgenticRAG | Advisory Chat screenshot |
| 3:33–4:03 | Trust, security and password reset | Security & data honesty slide |
| 4:03–4:30 | Quality and outcomes | Features & Evaluation slide |
| 4:30–5:00 | Technology and architecture | Technical Architecture & Stack slide |

---

## 1. Introduction (0:00–0:17)

Hi, welcome to InvestWise AI — a grounded portfolio intelligence platform for Indian investors. In the next five minutes, we will see the problem it solves, how it works in practice, and the technology behind it.

## 2. The Problem (0:17–0:51)

Today, an investor's money is scattered across stocks, mutual funds, insurance, loans, property, and annual reports. Bringing it all together by hand is slow, and mistakes are easy. General AI chatbots can also invent numbers, ignore your risk profile, and rarely show where an answer came from. InvestWise AI brings exact calculations, private user data, report search, and clear explanations into one safe workspace.

## 3. Solution and Deployment (0:51–1:29)

The platform uses a team of AI agents, but with one key rule: Python does the calculations. The agents coordinate the steps, and the language model only explains the results. When you ask a question, the agent plans the task, selects the right tool, retrieves evidence, and returns a clear answer with sources. The application is deployed on Render as a web service, so it can be opened from any browser. It is user-scoped, auditable, and designed to keep working even when external AI services are unavailable.

## 4. Dashboard Walkthrough (1:29–1:52)

Let's look at the live application. After a secure sign-in, the dashboard gives one command centre: portfolio value, risk profile, data coverage warnings, and long-term research ideas. Real-time data is labelled honestly, and missing data is never replaced with invented numbers.

## 5. Portfolio Walkthrough (1:52–2:12)

On the Portfolio page, holdings are valued using clearly labelled market data. You can review allocation, concentration, realised and unrealised profit or loss, and add or import holdings. The same screen also explains how each number was calculated.

## 6. Broker Import and Consolidation (2:12–2:28)

Broker import supports statements from platforms like Zerodha and ICICI Direct. You can preview every row before saving, and the consolidated portfolio shows stocks and mutual funds across all your accounts in one view.

## 7. Financial Health and Planning (2:28–2:53)

The Financial Health dashboard combines equity, mutual funds, deposits, insurance, loans, property, and pension into one net-worth view, with financial ratios, a priority action plan, downloadable PDF and Excel reports, plus dedicated pages for mutual funds, properties, loans, and retirement planning.

## 8. Advisory Chat and AgenticRAG (2:53–3:33)

Now the advisory chat. You can ask questions like: how does my portfolio compare with the NIFTY fifty? Or, what does the latest annual report say about a company? The agent routes the question to specialist tools and combines them with AgenticRAG, a document intelligence pipeline that reads annual reports, searches relevant passages, checks the evidence, and cites the exact financial year and page. If no AI key is available, deterministic answers still work, so the assistant remains useful and testable.

## 9. Trust, Security and Data Honesty (3:33–4:03)

Trust and safety are built in. Every request is tied to the signed-in user, passwords are hashed, and password reset uses secure single-use email links that expire in thirty minutes. The assistant cannot execute trades or guarantee returns. Every market quote is clearly labelled as delayed, simulated, stale, or unavailable, and research labels are withheld when verified data is missing.

## 10. Quality and Outcomes (4:03–4:30)

Quality is measured. The project includes sixty-two deterministic golden checks and ninety-three automated tests covering calculations, risk, citations, security, and fallbacks. The same checks validate every release before deployment. The result is one workspace that turns scattered records and reports into explainable financial intelligence, without trade execution.

## 11. Technology and Architecture — Final 30 Seconds (4:30–5:00)

Finally, the architecture. The frontend uses React, Vite, and TypeScript. FastAPI provides over twenty REST routers with JWT security. LangGraph orchestrates the advisory agent and shares nineteen user-scoped tools with an MCP bridge. AgenticRAG combines SQLite keyword search with ChromaDB, citing exact year and page. The app is deployed on Render with GitHub auto-deploy and health checks. Thank you.

---

## Production Notes

- **Runtime:** exactly 5:00; final 30 seconds show the architecture slide.
- **File size:** ~4.8 MB (well under the 20 MB limit).
- **Format:** MP4, H.264 video + AAC mono audio.
- **Live URL shown in demo:** https://investwise-ai-v0rp.onrender.com
