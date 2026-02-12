#!/usr/bin/env python3
"""
Transcript Search - Query historical conversation context.

Usage:
    python3 search.py "what did we discuss about auth"
    python3 search.py --recent 50  # Last 50 messages
    python3 search.py --date 2026-02-10 "config"
"""

import json
import sys
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional

SESSIONS_DIR = Path.home() / ".openclaw/agents/main/sessions"
INDEX_DIR = Path.home() / ".openclaw/workspace/memory/indexes"

def load_master_index() -> Dict:
    """Load the master index."""
    index_file = INDEX_DIR / "master-index.json"
    if index_file.exists():
        with open(index_file) as f:
            return json.load(f)
    return {}

def search_transcripts(query: str, max_results: int = 20, date_filter: Optional[str] = None) -> List[Dict]:
    """Search all transcripts for matching messages."""
    results = []
    query_lower = query.lower()
    query_terms = query_lower.split()
    
    # Get session files, newest first
    session_files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)
    session_files = [f for f in session_files if ".deleted" not in f.name and ".lock" not in f.name]
    
    for filepath in session_files[:10]:  # Check last 10 sessions
        with open(filepath) as f:
            for line in f:
                try:
                    entry = json.loads(line.strip())
                    
                    if entry.get("type") != "message":
                        continue
                    
                    msg = entry.get("message", {})
                    timestamp = entry.get("timestamp", "")
                    
                    # Date filter
                    if date_filter and not timestamp.startswith(date_filter):
                        continue
                    
                    # Extract text content
                    content = msg.get("content", [])
                    text_parts = []
                    for part in content:
                        if part.get("type") == "text":
                            text_parts.append(part.get("text", ""))
                    
                    full_text = " ".join(text_parts)
                    
                    # Check if query matches
                    text_lower = full_text.lower()
                    if all(term in text_lower for term in query_terms):
                        results.append({
                            "timestamp": timestamp,
                            "role": msg.get("role"),
                            "text": full_text[:500],  # Truncate for display
                            "session": filepath.stem[:8],
                            "score": sum(text_lower.count(term) for term in query_terms)
                        })
                        
                        if len(results) >= max_results:
                            break
                            
                except json.JSONDecodeError:
                    continue
        
        if len(results) >= max_results:
            break
    
    # Sort by relevance score
    results.sort(key=lambda x: x["score"], reverse=True)
    return results

def get_recent_messages(count: int = 50, role_filter: Optional[str] = None) -> List[Dict]:
    """Get the most recent messages across sessions."""
    messages = []
    
    session_files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)
    session_files = [f for f in session_files if ".deleted" not in f.name and ".lock" not in f.name]
    
    for filepath in session_files[:5]:  # Check last 5 sessions
        with open(filepath) as f:
            for line in f:
                try:
                    entry = json.loads(line.strip())
                    
                    if entry.get("type") != "message":
                        continue
                    
                    msg = entry.get("message", {})
                    role = msg.get("role")
                    
                    if role_filter and role != role_filter:
                        continue
                    
                    content = msg.get("content", [])
                    text_parts = []
                    for part in content:
                        if part.get("type") == "text":
                            text_parts.append(part.get("text", ""))
                    
                    full_text = " ".join(text_parts)
                    if full_text.strip():
                        messages.append({
                            "timestamp": entry.get("timestamp", ""),
                            "role": role,
                            "text": full_text[:300],
                            "session": filepath.stem[:8]
                        })
                        
                except json.JSONDecodeError:
                    continue
    
    # Sort by timestamp, most recent first
    messages.sort(key=lambda x: x["timestamp"], reverse=True)
    return messages[:count]

def get_context_around(query: str, before: int = 3, after: int = 3) -> List[Dict]:
    """Get messages around a matching message for context."""
    results = []
    query_lower = query.lower()
    
    session_files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)
    session_files = [f for f in session_files if ".deleted" not in f.name and ".lock" not in f.name]
    
    for filepath in session_files[:5]:
        messages = []
        with open(filepath) as f:
            for line in f:
                try:
                    entry = json.loads(line.strip())
                    if entry.get("type") == "message":
                        msg = entry.get("message", {})
                        content = msg.get("content", [])
                        text = " ".join(p.get("text", "") for p in content if p.get("type") == "text")
                        messages.append({
                            "timestamp": entry.get("timestamp", ""),
                            "role": msg.get("role"),
                            "text": text
                        })
                except:
                    continue
        
        # Find matches and get surrounding context
        for i, msg in enumerate(messages):
            if query_lower in msg["text"].lower():
                start = max(0, i - before)
                end = min(len(messages), i + after + 1)
                context = messages[start:end]
                results.append({
                    "match_index": i - start,
                    "context": context
                })
                if len(results) >= 3:  # Max 3 context windows
                    return results
    
    return results

def format_results(results: List[Dict]) -> str:
    """Format search results for display."""
    if not results:
        return "No results found."
    
    lines = [f"Found {len(results)} results:\n"]
    for i, r in enumerate(results, 1):
        ts = r.get("timestamp", "")[:16].replace("T", " ")
        role = r.get("role", "?")
        text = r.get("text", "")[:200]
        lines.append(f"{i}. [{ts}] {role}: {text}...")
        lines.append("")
    
    return "\n".join(lines)

def main():
    args = sys.argv[1:]
    
    if not args:
        print("Usage: search.py <query> | --recent <N> | --date <YYYY-MM-DD> <query>")
        return
    
    if args[0] == "--recent":
        count = int(args[1]) if len(args) > 1 else 50
        results = get_recent_messages(count)
        print(f"Last {len(results)} messages:\n")
        for r in results:
            ts = r.get("timestamp", "")[:16].replace("T", " ")
            role = r.get("role", "?")
            text = r.get("text", "")[:150]
            print(f"[{ts}] {role}: {text}")
            print()
    
    elif args[0] == "--date":
        date_filter = args[1] if len(args) > 1 else None
        query = " ".join(args[2:]) if len(args) > 2 else ""
        results = search_transcripts(query, date_filter=date_filter)
        print(format_results(results))
    
    elif args[0] == "--context":
        query = " ".join(args[1:])
        results = get_context_around(query)
        for i, r in enumerate(results):
            print(f"\n--- Context Window {i+1} ---")
            for j, msg in enumerate(r["context"]):
                marker = ">>>" if j == r["match_index"] else "   "
                ts = msg["timestamp"][:16].replace("T", " ")
                print(f"{marker} [{ts}] {msg['role']}: {msg['text'][:150]}")
    
    else:
        query = " ".join(args)
        results = search_transcripts(query)
        print(format_results(results))

if __name__ == "__main__":
    main()
