#!/usr/bin/env python3
"""
Transcript Miner - Extract insights from OpenClaw session transcripts.

Runs during heartbeats to build searchable indexes from conversation history.
Optimizes for QUALITY over speed - thorough extraction of valuable context.
"""

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict
from typing import List, Dict, Any, Optional
import hashlib

# Paths
SESSIONS_DIR = Path.home() / ".openclaw/agents/main/sessions"
OUTPUT_DIR = Path.home() / ".openclaw/workspace/memory/indexes"
STATE_FILE = OUTPUT_DIR / "miner-state.json"

def load_state() -> Dict:
    """Load miner state (which sessions have been processed)."""
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"processed_sessions": {}, "last_run": None}

def save_state(state: Dict):
    """Save miner state."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state["last_run"] = datetime.now().isoformat()
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def get_file_hash(filepath: Path) -> str:
    """Get hash of file to detect changes."""
    return hashlib.md5(filepath.read_bytes()).hexdigest()

def parse_session(filepath: Path) -> List[Dict]:
    """Parse a session JSONL file into message list."""
    messages = []
    session_meta = None
    
    with open(filepath) as f:
        for line in f:
            try:
                entry = json.loads(line.strip())
                
                if entry.get("type") == "session":
                    session_meta = entry
                    
                elif entry.get("type") == "message":
                    msg = entry.get("message", {})
                    content = msg.get("content", [])
                    
                    # Extract text content
                    text_parts = []
                    thinking_parts = []
                    tool_calls = []
                    
                    for part in content:
                        if part.get("type") == "text":
                            text_parts.append(part.get("text", ""))
                        elif part.get("type") == "thinking":
                            thinking_parts.append(part.get("thinking", ""))
                        elif part.get("type") == "toolCall":
                            tool_calls.append({
                                "name": part.get("name"),
                                "arguments": part.get("arguments", {})
                            })
                    
                    messages.append({
                        "timestamp": entry.get("timestamp"),
                        "role": msg.get("role"),
                        "text": "\n".join(text_parts),
                        "thinking": "\n".join(thinking_parts),
                        "tool_calls": tool_calls,
                        "model": msg.get("model"),
                    })
                    
            except json.JSONDecodeError:
                continue
    
    return messages, session_meta

def extract_decisions(messages: List[Dict]) -> List[Dict]:
    """Extract decisions and conclusions from conversation."""
    decisions = []
    
    decision_patterns = [
        r"(?:we('ll|'re going to|should|decided|will)|let's|going to|I('ll| will))\s+(.+?)(?:\.|$)",
        r"(?:decision|conclusion|agreed|confirmed):\s*(.+?)(?:\.|$)",
        r"(?:the plan is|strategy is|approach is)\s+(.+?)(?:\.|$)",
    ]
    
    for msg in messages:
        if msg["role"] == "assistant" and msg["text"]:
            text = msg["text"].lower()
            for pattern in decision_patterns:
                matches = re.findall(pattern, text, re.IGNORECASE)
                if matches:
                    for match in matches:
                        decision_text = match[-1] if isinstance(match, tuple) else match
                        if len(decision_text) > 20:  # Filter noise
                            decisions.append({
                                "text": decision_text.strip(),
                                "timestamp": msg["timestamp"],
                                "context": msg["text"][:200]
                            })
    
    return decisions

def extract_topics(messages: List[Dict]) -> Dict[str, int]:
    """Extract topics/themes discussed."""
    topic_counts = defaultdict(int)
    
    # Key terms to track
    key_terms = [
        "compaction", "memory", "context", "cost", "token", "model",
        "opus", "sonnet", "haiku", "heartbeat", "transcript",
        "fact-check", "verification", "hunch", "repertoire",
        "newspack", "wordpress", "blog", "mission control",
        "telegram", "email", "twilio", "sms",
        "github", "vercel", "deploy",
        "meshcore", "meshtastic", "radio", "ham",
        "brain sync", "work claude",
        "dean", "joe",
        "error", "crash", "fix", "bug",
        "api", "config", "auth", "token",
    ]
    
    for msg in messages:
        text = (msg.get("text", "") + " " + msg.get("thinking", "")).lower()
        for term in key_terms:
            if term in text:
                topic_counts[term] += 1
    
    return dict(sorted(topic_counts.items(), key=lambda x: x[1], reverse=True))

def extract_action_items(messages: List[Dict]) -> List[Dict]:
    """Extract action items and TODOs."""
    actions = []
    
    action_patterns = [
        r"(?:TODO|FIXME|ACTION|NEXT):\s*(.+?)(?:\n|$)",
        r"(?:need to|should|must|have to|going to)\s+(.+?)(?:\.|$)",
        r"(?:reminder|don't forget|remember to)\s+(.+?)(?:\.|$)",
        r"(?:I'll|I will|let me)\s+(.+?)(?:\.|$)",
    ]
    
    for msg in messages:
        if msg["text"]:
            for pattern in action_patterns:
                matches = re.findall(pattern, msg["text"], re.IGNORECASE)
                for match in matches:
                    if len(match) > 15 and len(match) < 200:
                        actions.append({
                            "text": match.strip(),
                            "timestamp": msg["timestamp"],
                            "role": msg["role"]
                        })
    
    return actions

def extract_lessons(messages: List[Dict]) -> List[Dict]:
    """Extract lessons learned and insights."""
    lessons = []
    
    lesson_patterns = [
        r"(?:lesson|insight|learned|realized|important):\s*(.+?)(?:\.|$)",
        r"(?:key takeaway|the point is|this means)\s+(.+?)(?:\.|$)",
        r"(?:mistake|error|wrong|shouldn't have)\s+(.+?)(?:\.|$)",
        r"(?:this is why|that's why|because)\s+(.+?)(?:\.|$)",
    ]
    
    for msg in messages:
        if msg["role"] == "assistant" and msg["text"]:
            for pattern in lesson_patterns:
                matches = re.findall(pattern, msg["text"], re.IGNORECASE)
                for match in matches:
                    if len(match) > 20:
                        lessons.append({
                            "text": match.strip(),
                            "timestamp": msg["timestamp"],
                        })
    
    return lessons

def extract_people(messages: List[Dict]) -> Dict[str, List[str]]:
    """Extract mentions of people and what was discussed about them."""
    people = defaultdict(list)
    
    # Known people
    known_people = ["joe", "dean", "joie"]
    
    for msg in messages:
        text = msg.get("text", "").lower()
        for person in known_people:
            if person in text:
                # Get sentence containing the mention
                sentences = re.split(r'[.!?]', msg.get("text", ""))
                for sentence in sentences:
                    if person in sentence.lower() and len(sentence) > 20:
                        people[person].append({
                            "context": sentence.strip()[:200],
                            "timestamp": msg["timestamp"]
                        })
    
    return dict(people)

def extract_code_and_files(messages: List[Dict]) -> List[Dict]:
    """Extract file paths and code snippets mentioned."""
    files = []
    
    for msg in messages:
        # Look for file paths
        if msg.get("tool_calls"):
            for call in msg["tool_calls"]:
                if call["name"] in ["read", "write", "edit"]:
                    path = call["arguments"].get("path") or call["arguments"].get("file_path")
                    if path:
                        files.append({
                            "path": path,
                            "action": call["name"],
                            "timestamp": msg["timestamp"]
                        })
    
    return files

def build_daily_summary(messages: List[Dict], session_id: str) -> Dict:
    """Build a comprehensive summary of a session."""
    return {
        "session_id": session_id,
        "message_count": len(messages),
        "user_messages": len([m for m in messages if m["role"] == "user"]),
        "assistant_messages": len([m for m in messages if m["role"] == "assistant"]),
        "topics": extract_topics(messages),
        "decisions": extract_decisions(messages)[:20],  # Top 20
        "action_items": extract_action_items(messages)[:20],
        "lessons": extract_lessons(messages)[:10],
        "people": extract_people(messages),
        "files_touched": extract_code_and_files(messages)[:50],
        "first_message": messages[0]["timestamp"] if messages else None,
        "last_message": messages[-1]["timestamp"] if messages else None,
    }

def build_master_index(all_summaries: List[Dict]) -> Dict:
    """Build a master index across all sessions."""
    master = {
        "generated": datetime.now().isoformat(),
        "session_count": len(all_summaries),
        "total_messages": sum(s["message_count"] for s in all_summaries),
        "all_topics": defaultdict(int),
        "all_decisions": [],
        "all_action_items": [],
        "all_lessons": [],
        "all_files": defaultdict(int),
        "people_mentions": defaultdict(int),
    }
    
    for summary in all_summaries:
        # Aggregate topics
        for topic, count in summary.get("topics", {}).items():
            master["all_topics"][topic] += count
        
        # Collect decisions
        master["all_decisions"].extend(summary.get("decisions", []))
        
        # Collect action items
        master["all_action_items"].extend(summary.get("action_items", []))
        
        # Collect lessons
        master["all_lessons"].extend(summary.get("lessons", []))
        
        # Aggregate files
        for f in summary.get("files_touched", []):
            master["all_files"][f["path"]] += 1
        
        # Aggregate people
        for person, mentions in summary.get("people", {}).items():
            master["people_mentions"][person] += len(mentions)
    
    # Sort and convert
    master["all_topics"] = dict(sorted(master["all_topics"].items(), key=lambda x: x[1], reverse=True)[:50])
    master["all_files"] = dict(sorted(master["all_files"].items(), key=lambda x: x[1], reverse=True)[:50])
    master["people_mentions"] = dict(master["people_mentions"])
    
    # Sort by timestamp, most recent first
    master["all_decisions"] = sorted(master["all_decisions"], key=lambda x: x.get("timestamp", ""), reverse=True)[:50]
    master["all_action_items"] = sorted(master["all_action_items"], key=lambda x: x.get("timestamp", ""), reverse=True)[:50]
    master["all_lessons"] = sorted(master["all_lessons"], key=lambda x: x.get("timestamp", ""), reverse=True)[:30]
    
    return master

def run_miner(full_rebuild: bool = False, max_sessions: int = 20):
    """Run the transcript miner."""
    print(f"🔍 Transcript Miner starting...")
    
    state = load_state()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Find session files
    session_files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)
    session_files = [f for f in session_files if ".deleted" not in f.name and ".lock" not in f.name]
    
    print(f"📁 Found {len(session_files)} session files")
    
    # Process sessions
    all_summaries = []
    processed = 0
    
    for filepath in session_files[:max_sessions]:
        session_id = filepath.stem
        file_hash = get_file_hash(filepath)
        
        # Check if already processed (and unchanged)
        if not full_rebuild:
            prev = state["processed_sessions"].get(session_id, {})
            if prev.get("hash") == file_hash:
                # Load cached summary
                summary_file = OUTPUT_DIR / f"session-{session_id}.json"
                if summary_file.exists():
                    with open(summary_file) as f:
                        all_summaries.append(json.load(f))
                    continue
        
        print(f"  Processing: {session_id[:8]}...")
        
        # Parse and extract
        messages, session_meta = parse_session(filepath)
        if not messages:
            continue
            
        summary = build_daily_summary(messages, session_id)
        all_summaries.append(summary)
        
        # Save session summary
        summary_file = OUTPUT_DIR / f"session-{session_id}.json"
        with open(summary_file, "w") as f:
            json.dump(summary, f, indent=2)
        
        # Update state
        state["processed_sessions"][session_id] = {
            "hash": file_hash,
            "processed_at": datetime.now().isoformat(),
            "message_count": len(messages)
        }
        
        processed += 1
    
    # Build master index
    print(f"📊 Building master index from {len(all_summaries)} sessions...")
    master = build_master_index(all_summaries)
    
    master_file = OUTPUT_DIR / "master-index.json"
    with open(master_file, "w") as f:
        json.dump(master, f, indent=2)
    
    # Save state
    save_state(state)
    
    # Generate human-readable summary
    readable = generate_readable_summary(master)
    readable_file = OUTPUT_DIR / "SUMMARY.md"
    with open(readable_file, "w") as f:
        f.write(readable)
    
    print(f"✅ Done! Processed {processed} new sessions.")
    print(f"   Master index: {master_file}")
    print(f"   Readable summary: {readable_file}")
    
    return master

def generate_readable_summary(master: Dict) -> str:
    """Generate human-readable summary markdown."""
    lines = [
        "# Transcript Mining Summary",
        f"*Generated: {master['generated']}*",
        "",
        f"**Sessions analyzed:** {master['session_count']}",
        f"**Total messages:** {master['total_messages']}",
        "",
        "## Top Topics",
        ""
    ]
    
    for topic, count in list(master["all_topics"].items())[:20]:
        lines.append(f"- **{topic}**: {count} mentions")
    
    lines.extend([
        "",
        "## Recent Decisions",
        ""
    ])
    
    for d in master["all_decisions"][:10]:
        lines.append(f"- {d['text'][:100]}...")
    
    lines.extend([
        "",
        "## Action Items",
        ""
    ])
    
    for a in master["all_action_items"][:10]:
        lines.append(f"- {a['text'][:100]}...")
    
    lines.extend([
        "",
        "## Lessons Learned",
        ""
    ])
    
    for l in master["all_lessons"][:10]:
        lines.append(f"- {l['text'][:100]}...")
    
    lines.extend([
        "",
        "## Most Touched Files",
        ""
    ])
    
    for path, count in list(master["all_files"].items())[:15]:
        lines.append(f"- `{path}`: {count} times")
    
    lines.extend([
        "",
        "## People Mentions",
        ""
    ])
    
    for person, count in master["people_mentions"].items():
        lines.append(f"- **{person}**: {count} mentions")
    
    return "\n".join(lines)

if __name__ == "__main__":
    import sys
    full_rebuild = "--full" in sys.argv
    run_miner(full_rebuild=full_rebuild)
