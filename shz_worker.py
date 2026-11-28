"""Qo'shiqni tovushdan aniqlaydi (shazamio). Alohida muhitda ishga tushiriladi.

Ishlatish: python shz_worker.py audio.mp3  ->  stdout: {"title": "...", "artist": "..."}
"""
import asyncio
import json
import sys


async def main(path: str) -> dict:
    from shazamio import Shazam

    shazam = Shazam()
    fn = getattr(shazam, "recognize", None) or shazam.recognize_song
    out = await fn(path)
    track = (out or {}).get("track") or {}
    if not track:
        return {"error": "not_found"}
    return {"title": track.get("title", ""), "artist": track.get("subtitle", "")}


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(main(sys.argv[1])), ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"error": str(e)[:200]}))
