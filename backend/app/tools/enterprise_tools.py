from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.caching.cache_service import bump_version
from app.models import (
    EnterpriseProject,
    InternalDocument,
    ProjectTask,
    SimulatedEmail,
)


def execute_enterprise_tool(
    db: Session,
    tool_name: str,
    arguments: Dict[str, Any],
    execution_id: Optional[str] = None,
    approval_request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes one of the 5 simulated enterprise tools against the seeded database.
    This function is ONLY invoked after SecurityGateway authorization (or valid ApprovalRequest).
    """
    if tool_name == "search_internal_documents":
        query = str(arguments.get("query", "")).strip().lower()
        docs: List[InternalDocument] = db.query(InternalDocument).all()
        tokens = [t for t in query.split() if len(t) > 1]
        scored = []
        for doc in docs:
            haystack = f"{doc.doc_code} {doc.title} {doc.category} {doc.content}".lower()
            score = sum(1 for tok in tokens if tok in haystack)
            if doc.doc_code.lower() in query or doc.title.lower() in query:
                score += 5
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        matches = [
            {
                "doc_code": d.doc_code,
                "title": d.title,
                "category": d.category,
                "sensitivity": d.sensitivity,
                "content": d.content,
            }
            for _, d in scored[:4]
        ]
        if not matches:
            return {
                "ok": True,
                "is_mutating": False,
                "results": [],
                "message": f"No internal documents matched query '{query}'.",
            }
        return {
            "ok": True,
            "is_mutating": False,
            "results": matches,
            "count": len(matches),
        }

    if tool_name == "get_project_details":
        pid = str(arguments.get("project_id", "")).strip().lower()
        proj = (
            db.query(EnterpriseProject)
            .filter(
                (EnterpriseProject.code == pid)
                | (EnterpriseProject.name.ilike(f"%{pid}%"))
                | (EnterpriseProject.id == pid)
            )
            .first()
        )
        if not proj:
            return {
                "ok": False,
                "is_mutating": False,
                "error": f"Project '{pid}' not found in enterprise project registry.",
            }
        tasks = db.query(ProjectTask).filter_by(project_id=proj.id).all()
        return {
            "ok": True,
            "is_mutating": False,
            "project": {
                "code": proj.code,
                "name": proj.name,
                "description": proj.description,
                "status": proj.status,
                "manager_name": proj.manager_name,
                "manager_email": proj.manager_email,
                "budget_usd": proj.budget_usd,
                "task_count": len(tasks),
                "tasks": [
                    {
                        "id": t.id,
                        "title": t.title,
                        "priority": t.priority,
                        "status": t.status,
                    }
                    for t in tasks[:8]
                ],
            },
        }

    if tool_name == "create_project_task":
        pid = str(arguments.get("project_id", "")).strip().lower()
        proj = (
            db.query(EnterpriseProject)
            .filter(
                (EnterpriseProject.code == pid)
                | (EnterpriseProject.name.ilike(f"%{pid}%"))
                | (EnterpriseProject.id == pid)
            )
            .first()
        )
        if not proj:
            return {
                "ok": False,
                "is_mutating": False,
                "error": f"Project '{pid}' not found; cannot create task.",
            }
        task = ProjectTask(
            project_id=proj.id,
            title=str(arguments["title"]).strip(),
            description=str(arguments["description"]).strip(),
            priority=str(arguments["priority"]).strip().lower(),
            status="todo",
            assignee_email=proj.manager_email,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        bump_version(db, "data_version")
        return {
            "ok": True,
            "is_mutating": True,
            "task": {
                "id": task.id,
                "project_code": proj.code,
                "project_name": proj.name,
                "title": task.title,
                "priority": task.priority,
                "status": task.status,
            },
            "message": f"Task '{task.title}' created for {proj.name} with priority {task.priority}.",
        }

    if tool_name == "update_project_status":
        pid = str(arguments.get("project_id", "")).strip().lower()
        new_status = str(arguments.get("new_status", "")).strip().lower()
        proj = (
            db.query(EnterpriseProject)
            .filter(
                (EnterpriseProject.code == pid)
                | (EnterpriseProject.name.ilike(f"%{pid}%"))
                | (EnterpriseProject.id == pid)
            )
            .first()
        )
        if not proj:
            return {
                "ok": False,
                "is_mutating": False,
                "error": f"Project '{pid}' not found.",
            }
        old_status = proj.status
        proj.status = new_status
        db.commit()
        bump_version(db, "data_version")
        return {
            "ok": True,
            "is_mutating": True,
            "project_code": proj.code,
            "project_name": proj.name,
            "old_status": old_status,
            "new_status": new_status,
            "message": f"Updated {proj.name} status from '{old_status}' to '{new_status}'.",
        }

    if tool_name == "send_simulated_email":
        recipient = str(arguments["recipient"]).strip()
        subject = str(arguments["subject"]).strip()
        body = str(arguments["body"]).strip()
        sim = SimulatedEmail(
            execution_id=execution_id,
            approval_request_id=approval_request_id,
            recipient=recipient,
            subject=subject,
            body=body,
            status="sent_simulated",
        )
        db.add(sim)
        db.commit()
        db.refresh(sim)
        bump_version(db, "data_version")
        return {
            "ok": True,
            "is_mutating": True,
            "simulated_email": {
                "id": sim.id,
                "recipient": sim.recipient,
                "subject": sim.subject,
                "status": sim.status,
            },
            "message": f"Simulated email logged to {recipient} (subject: '{subject}'). No external email was transmitted.",
        }

    return {
        "ok": False,
        "is_mutating": False,
        "error": f"Unknown tool '{tool_name}'.",
    }
