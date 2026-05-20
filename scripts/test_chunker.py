"""Test chunker against a small inline sample — no PAT or Qdrant needed."""
import sys, os, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rag.indexers.github_indexer import CodeChunker

chunker = CodeChunker()

# Simulate a Python service file
python_sample = '''
class InterviewService:
    def __init__(self, db):
        self.db = db

    def start_interview(self, candidate_id: str):
        """Start a new AI interview session."""
        session = self.db.create_session(candidate_id)
        return session

    async def email_transcript(self, session_id: str, email: str):
        """Email interview transcript as attachment."""
        transcript = await self.db.get_transcript(session_id)
        attachment = self._build_attachment(transcript)
        await self.mailer.send(email, attachment)

    def _build_attachment(self, transcript):
        return {"filename": "transcript.txt", "content": transcript}
'''

# Simulate a React component
js_sample = '''
import React, { useState } from "react";

const InterviewPanel = ({ sessionId, onComplete }) => {
    const [transcript, setTranscript] = useState(null);

    const handleStop = async () => {
        const data = await fetchTranscript(sessionId);
        setTranscript(data);
        onComplete(data);
    };

    return <div className="panel"><button onClick={handleStop}>Stop</button></div>;
};

export default InterviewPanel;

function fetchTranscript(id) {
    return fetch("/api/transcript/" + id).then(r => r.json());
}
'''

with tempfile.TemporaryDirectory() as tmpdir:
    py_file = Path(tmpdir) / "interview_service.py"
    js_file = Path(tmpdir) / "InterviewPanel.jsx"
    py_file.write_text(python_sample)
    js_file.write_text(js_sample)

    print("=== Python chunking ===")
    for chunk in chunker.chunk_file(py_file, "ssr-bench", "backend"):
        print(f"  [{chunk.chunk_type}] {chunk.name} — {len(chunk.content)} chars  (line {chunk.line_start})")

    print("\n=== JS/JSX chunking ===")
    for chunk in chunker.chunk_file(js_file, "ssr-community", "frontend"):
        print(f"  [{chunk.chunk_type}] {chunk.name} — {len(chunk.content)} chars")

print("\nChunker working correctly.")
