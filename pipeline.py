import os
import asyncio
import smtplib
from typing import TypedDict, List, Optional, Literal
from dotenv import load_dotenv
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import interrupt, Command
from langchain_groq import ChatGroq
from langfuse import get_client
from langfuse.langchain import CallbackHandler

load_dotenv()

asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Initialize Langfuse client
langfuse = get_client()
 
# Initialize Langfuse CallbackHandler for Langchain (tracing)
langfuse_handler = CallbackHandler()

API_KEY = os.environ.get("GROQ_API_KEY")
DB_URI = os.getenv("DB_URI")

llm = ChatGroq(model="llama-3.1-8b-instant", api_key=API_KEY, temperature=0)

class EmailState(TypedDict):
    user_request: str
    email_draft: Optional[str]
    feedback: Optional[str]
    approved: Optional[bool]
    history: List[str]

async def generate_email(state: EmailState):
    """Generates an email draft asynchronously."""
    
    prompt = (
        "Generate only an email (Subject and body). Do NOT include any preface, explanations, "
        "or example headings. Keep it short (3-5 sentences). Tone: professional. "
        f"User request: {state['user_request']}"
    )
    if state.get("feedback"):
        prompt += (
            "\nRevise the email according to this feedback: "
            + state["feedback"]
        )
    
    response = await llm.ainvoke(prompt)
    email = response.content

    return {
        "email_draft": email,
        "history": state["history"] + [email],
        "approved": None
    }

def human_review(state: EmailState):
    """Interrupts execution to ask the human for review."""
        
    response = interrupt({
        "current_draft": state["email_draft"],
        "question": "Review the draft. yes/no + feedback"
    })
    
    print(f"Human Decision Received: {response['status']}")
    
    if response["status"] == "approve":
        return {"approved": True, "feedback": None}
    else:
        return {
            "approved": False,
            "feedback": response["feedback"],
            "history": state["history"] + [response["feedback"]]
        }

def make_send_email_node(sender_email: str, sender_password: str, receiver_email: str):
    """Factory that returns a send_email node with credentials baked in via closure."""

    async def send_email(state: EmailState):
        draft = state["email_draft"]

        # Parse Subject and Body from LLM draft
        lines = draft.strip().splitlines()
        subject = ""
        body_lines = []
        parsing_body = False

        for line in lines:
            if line.lower().startswith("subject:") and not parsing_body:
                subject = line.split(":", 1)[1].strip()
            elif line.strip() == "" and subject and not parsing_body:
                parsing_body = True
            elif parsing_body:
                body_lines.append(line)

        body = "\n".join(body_lines).strip() or draft  # fallback to full draft

        try:
            msg = MIMEMultipart()
            msg["From"] = sender_email       # from closure
            msg["To"] = receiver_email       # from closure
            msg["Subject"] = subject

            msg.attach(MIMEText(body, "plain"))

            server = smtplib.SMTP("smtp.gmail.com", 587)
            server.starttls()
            server.login(sender_email, sender_password)  # from closure
            server.send_message(msg)
            server.quit()

            print(f"✅ Email sent to {receiver_email}")
        except Exception as e:
            print(f"❌ Error sending email: {e}")

        return {"email_draft": state["email_draft"]}

    return send_email  # <-- returns the node function with credentials captured


def route_after_review(state: EmailState) -> Literal["send_email", "generate_email"]:
    if state.get("approved"):
        print("E-mail approved.....!!!")
        return "send_email"
    return "generate_email"

def build_graph(sender_email: str, sender_password: str, receiver_email: str):
    builder = StateGraph(EmailState)

    builder.add_node("generate_email", generate_email)
    builder.add_node("human_review", human_review)
    builder.add_node("send_email", make_send_email_node(sender_email, sender_password, receiver_email))

    builder.set_entry_point("generate_email")
    builder.add_edge("generate_email", "human_review")
    builder.add_conditional_edges("human_review", route_after_review)
    builder.add_edge("send_email", END)

    return builder

async def main():
    async with AsyncPostgresSaver.from_conn_string(DB_URI) as checkpointer:
        await checkpointer.setup()
        builder = build_graph()
        graph = builder.compile(checkpointer=checkpointer)

        thread_id = "email-01"
        config = {"configurable": {"thread_id": thread_id}}#, "callbacks": [langfuse_handler]}

        initial_input = {
            "user_request": "Write an unprofessional and unclear email to send to hr",
            "history": [],
            "feedback": None,
            "approved": None,
            "email_draft": None,
        }
        
        current_input = initial_input
        resume_command = None

        while True:
            if resume_command:
                await graph.ainvoke(resume_command, config)
            else:
                await graph.ainvoke(current_input, config)

            snapshot = await graph.aget_state(config)
            
            if snapshot.tasks and snapshot.tasks[0].interrupts:
                print("\n!!! GRAPH INTERRUPTED FOR HUMAN REVIEW !!!")
                
                interrupt_value = snapshot.tasks[0].interrupts[0].value
                print(f"\n--- DRAFT EMAIL ---\n{interrupt_value['current_draft']}\n-------------------")
                
                user_decision = input("Type 'approve' to send, or type your feedback to rewrite: ").strip()
                
                if user_decision.lower() == "approve":
                    resume_payload = {"status": "approve"}
                else:
                    resume_payload = {"status": "reject", "feedback": user_decision}
                
                resume_command = Command(resume=resume_payload)
                print("[System] Resuming graph with human input...")
            else:
                print("\n[System] Workflow Completed Successfully.")
                break

if __name__ == "__main__":
    asyncio.run(main())