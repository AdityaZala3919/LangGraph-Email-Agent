import os
from dotenv import load_dotenv
from fastapi import FastAPI, Form, HTTPException
from langgraph.checkpoint.postgres import PostgresSaver
from contextlib import asynccontextmanager
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from typing import Optional
from psycopg_pool import AsyncConnectionPool

from pipeline import build_graph

load_dotenv()

DB_URI = os.getenv("DB_URI")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    
    pool = AsyncConnectionPool(conninfo=DB_URI, max_size=20)
    
    async with AsyncPostgresSaver.from_conn_string(DB_URI) as tmp:
        await tmp.setup()

    print("✅ System Ready")
    yield
    
    await pool.close()

app = FastAPI(lifespan=lifespan, title="LangGraph e-mail Agent")

pool = None

@app.get("/health")
def get_health():
    return {"status": "Ok"}

@app.get("/ready")
def ready():
    try:
        with PostgresSaver.from_conn_string(DB_URI):
            pass
        return {"ready": True}
    except Exception:
        return {"ready": False}


@app.post("/email/start")
async def start_email_pipeline(
    user_query: str = Form(),
    thread_id: str = Form(),
    sender_email: str = Form(),
    sender_password: str = Form(),
    receiver_email: str = Form(),
):
    config = {"configurable": {"thread_id": thread_id}}

    # Build a fresh graph with credentials injected into the send_email node
    checkpointer = AsyncPostgresSaver(pool)
    graph = build_graph(sender_email, sender_password, receiver_email).compile(checkpointer=checkpointer)

    initial_input = {
        "user_request": user_query,
        "history": [],
        "feedback": None,
        "approved": None,
        "email_draft": None,
    }

    await graph.ainvoke(initial_input, config)
    snapshot = await graph.aget_state(config)

    if snapshot.tasks and snapshot.tasks[0].interrupts:
        interrupt_value = snapshot.tasks[0].interrupts[0].value
        return {
            "status": "awaiting_review",
            "thread_id": thread_id,
            "draft": interrupt_value["current_draft"],
            "question": interrupt_value["question"],
        }

    return {"status": "completed", "thread_id": thread_id}

  
@app.post("/email/review")
async def review_email(
    thread_id: str = Form(),
    decision: str = Form(),
    feedback: Optional[str] = Form(None),
    sender_email: str = Form(),
    sender_password: str = Form(),
    receiver_email: str = Form(),
):
    config = {"configurable": {"thread_id": thread_id}}

    if decision.lower() == "approve":
        resume_payload = {"status": "approve"}
    else:
        if not feedback:
            raise HTTPException(status_code=400, detail="Feedback required when rejecting.")
        resume_payload = {"status": "reject", "feedback": feedback}

    # Rebuild graph with same credentials so send_email node works on resume
    checkpointer = AsyncPostgresSaver(pool)
    graph = build_graph(sender_email, sender_password, receiver_email).compile(checkpointer=checkpointer)

    await graph.ainvoke(Command(resume=resume_payload), config)
    snapshot = await graph.aget_state(config)

    if snapshot.tasks and snapshot.tasks[0].interrupts:
        interrupt_value = snapshot.tasks[0].interrupts[0].value
        return {
            "status": "awaiting_review",
            "thread_id": thread_id,
            "draft": interrupt_value["current_draft"],
            "question": interrupt_value["question"],
        }

    return {"status": "completed", "thread_id": thread_id}

"""
get-
    /health
    /ready

post-

"""