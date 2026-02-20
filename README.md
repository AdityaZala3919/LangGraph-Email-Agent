# 🚀 LangGraph Email Agent

> AI-powered email composition with human-in-the-loop review using LangGraph, FastAPI, and LLMs.

---

## 📖 Description

An intelligent workflow system that generates professional email drafts using Groq's Llama 3.1, implements human-in-the-loop review with interrupts, iteratively refines based on feedback, and automatically sends via Gmail SMTP. State persists in PostgreSQL across sessions.

---

## ✨ Features

- 🤖 AI-powered email generation with Groq LLM
- ✋ Human-in-the-loop approval/feedback mechanism
- 🔄 Iterative refinement based on feedback
- 💾 PostgreSQL state persistence
- 📨 Gmail SMTP integration
- 🔐 Secure credential handling via closures
- ⚡ Async/await throughout

---

## 🏗️ Architecture

```
User Request → [Generate Email] → [Human Review] 
                                      ↓
                          ┌─→ Approve → [Send Email]
                          └─→ Reject + Feedback → (loop back)
```

**Project Structure**
```
├── app.py          # FastAPI endpoints & lifespan management
├── pipeline.py     # LangGraph workflow definition
└── README.md
```

---

## ⚙️ Setup

**Prerequisites:** Python 3.10+, PostgreSQL, Groq API key, Gmail app password

**Install:**
```bash
pip install fastapi uvicorn python-dotenv langgraph langchain-groq psycopg psycopg-pool
```

**Config (.env):**
```env
DB_URI=postgresql://user:password@localhost:5432/email_agent_db
GROQ_API_KEY=your_key_here
```

---

## ▶️ Usage

**Start server:**
```bash
uvicorn app:app --reload
```

**Start pipeline:**
```bash
curl -X POST http://localhost:8000/email/start \
  -F "user_query=Write a meeting request email" \
  -F "thread_id=email-001" \
  -F "sender_email=your@gmail.com" \
  -F "sender_password=app_password" \
  -F "receiver_email=recipient@example.com"
```

**Review email:**
```bash
curl -X POST http://localhost:8000/email/review \
  -F "thread_id=email-001" \
  -F "decision=approve" \
  -F "sender_email=your@gmail.com" \
  -F "sender_password=app_password" \
  -F "receiver_email=recipient@example.com"
```

---

## 🧠 Key Learnings

1. **Interrupts enable true human-in-the-loop workflows** - LangGraph maintains state and resumes from checkpoints
2. **Closures for credential isolation** - Factory functions prevent secrets from entering graph state
3. **PostgreSQL checkpointing ensures resilience** - Workflows survive restarts and run on any server instance
4. **Async patterns improve efficiency** - Handle multiple concurrent workflows without blocking
5. **TypedDict provides type safety** - Self-documenting code with early error detection

---