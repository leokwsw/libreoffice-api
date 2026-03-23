import os
import shutil
import subprocess
import uuid
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

app = FastAPI()

BASE_TEMP_DIR = "/tmp/convert"
ALLOWED_EXTENSIONS = {".doc", ".docx", ".ppt", ".pptx"}

os.makedirs(BASE_TEMP_DIR, exist_ok=True)


def cleanup_dir(path: str):
    shutil.rmtree(path, ignore_errors=True)


def run_libreoffice(input_path: str, output_dir: str, timeout=60):
    input_file = Path(input_path)
    output_pdf = Path(output_dir) / f"{input_file.stem}.pdf"

    cmd = [
        "libreoffice",
        "--headless",
        "--nologo",
        "--nolockcheck",
        "--nodefault",
        "--nofirststartwizard",
        "--convert-to", "pdf",
        "--outdir", output_dir,
        input_path,
    ]

    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=True,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Conversion timeout")
    except subprocess.CalledProcessError as e:
        raise HTTPException(
            500,
            f"LibreOffice failed: {e.stderr or e.stdout}"
        )

    if not output_pdf.exists():
        raise HTTPException(
            500,
            f"PDF not generated: {result.stdout} {result.stderr}"
        )

    return str(output_pdf)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/convert")
async def convert(file: UploadFile = File(...)):
    suffix = Path(file.filename).suffix.lower()

    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only doc/docx/ppt/pptx allowed")

    job_id = str(uuid.uuid4())
    job_dir = os.path.join(BASE_TEMP_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)

    input_path = os.path.join(job_dir, file.filename)

    try:
        with open(input_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        pdf_path = run_libreoffice(input_path, job_dir)

        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            filename=f"{Path(file.filename).stem}.pdf",
            background=BackgroundTask(cleanup_dir, job_dir)
        )

    except Exception:
        cleanup_dir(job_dir)
        raise

    finally:
        file.file.close()
