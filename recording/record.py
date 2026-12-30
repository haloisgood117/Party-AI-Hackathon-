"""Record the walkthrough by driving the real running app in a browser.

    pip install playwright && playwright install chromium
    python recording/record.py [app address] [--evidence "Your measured results"]

The address defaults to http://127.0.0.1:8001. Use --evidence only for counts you measured.

Nothing is mocked: the script types the workbook replies and the app answers.
Start the app with the real AI first: see README.md.
Captions sit under the app, outside its page. The result is recording/walkthrough.webm.
The script stops with an error if a step doesn't show what the caption says.
"""
import argparse
import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

args = argparse.ArgumentParser()
args.add_argument("url", nargs="?", default="http://127.0.0.1:8001")
args.add_argument("--evidence", default="")
args = args.parse_args()
URL = args.url
HERE = Path(__file__).parent
W, H = 1920, 1080

STAGE = f"""<!doctype html><style>
body {{ margin: 0; background: #17264d; overflow: hidden; }}
iframe {{ border: 0; width: {W}px; height: {H - 140}px; display: block; }}
#cap {{ height: 140px; box-sizing: border-box; padding: 0 90px; display: flex; align-items: center; justify-content: center;
  color: #fff; font: 500 38px/1.3 "Segoe UI", "DM Sans", Arial, sans-serif; text-align: center; text-wrap: balance;
  border-top: 4px solid #ffcf3f; }}
</style><iframe src="{URL}"></iframe><div id="cap"></div>"""

expect.set_options(timeout=120_000)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": W, "height": H}, record_video_dir=str(HERE),
                                      record_video_size={"width": W, "height": H})
        page = context.new_page()
        began, shots = time.time(), []
        app = page.frame_locator("iframe")

        def caption(text, hold=0.0):
            page.evaluate("t => document.getElementById('cap').textContent = t", text)
            print(f"{int(time.time() - began) // 60}:{int(time.time() - began) % 60:02d}  {text}", flush=True)
            page.wait_for_timeout(hold * 1000)

        def shot(name):
            seconds = int(time.time() - began)
            shots.append(f"{seconds // 60}:{seconds % 60:02d}  {name}")

        def say(text, then, pause=1.5):
            """Type like a person, send, wait for the app's own answer, leave time to read it."""
            page.mouse.move(W / 2, H - 5)        # rest the mouse on the caption, so no button lights up
            app.locator("#reply").press_sequentially(text, delay=55)
            page.wait_for_timeout(350)
            app.locator("#reply").press("Enter")
            for _ in range(300):                 # wait for the answer, or stop if the AI call failed
                if app.locator("#send", has_text="Try again").is_visible():
                    raise SystemExit("The AI didn't answer that turn. Wait a minute, then record again.")
                if then[1] in " ".join(app.locator(then[0]).all_inner_texts()[-1:]):
                    break
                page.wait_for_timeout(100)
            expect(app.locator(then[0]).last).to_contain_text(then[1])
            page.wait_for_timeout(pause * 1000)

        def fresh():
            page.set_content(STAGE)
            expect(app.locator("#start")).to_be_visible()
            app.locator("html").evaluate("e => e.style.fontSize = '20px'")   # larger text for the video

        # The four required steps with patient T4
        fresh()
        shot("1 Start")
        caption("For a patient at home: a short daily check-in that they control. Every patient here is made up.", 5)
        app.locator("#start").click()
        caption("1. Start. Short answers have big buttons, or patients can type in their own words.", 5)
        say("Low.", (".bot", "pain"), 2)

        shot("2 Ask again")
        caption("2. Ask again. “12” isn’t on the 0 to 10 scale. Watch the Pain step on the left.", 2)
        say("12.", (".bot", "whole number"), 1)
        caption("The chat stays on pain and asks again. The Pain step is still empty: 12 was never saved.", 6)
        say("Okay, 9.", (".bot", "sleep"), 1)
        caption("Now 9 is saved.", 3)

        shot("Finish T4")
        caption("The patient answers in plain words. AI reads the reply, then code checks it against what they said.")
        say("Five and a half hours.", (".bot", "symptoms"), 2.5)
        say("A headache since yesterday.", (".bot", "summary"), .5)

        shot("3 Review and confirm")
        caption("3. Review. Each answer sits beside the patient’s own words, and any line can be changed.", 9)
        caption("Nothing is final until the patient agrees.", 2)
        say("Yes.", ("#record", "confirmed"), .5)

        shot("4 Record")
        for text in ("9", "5.5", "A headache since yesterday.", "Yes"):
            expect(app.locator("#record td", has_text=text).first).to_be_visible()
        caption("4. The record: mood 2, pain 9, sleep_hours 5.5, the exact symptom wording, and confirmed Yes.", 11)

        # A harder case: patient T10
        fresh()
        shot("Extra: patient T10")
        caption("A different patient, T10. This one asks for medical advice, then corrects an answer.", 3)
        app.locator("#start").click()
        say("A bit low today.", (".bot", "pain"), .5)
        say("3.", (".bot", "sleep"), .5)
        say("7 hours.", (".bot", "symptoms"), .5)
        say("A rash on my arm. Is it from the new cream?", (".bot:nth-last-child(2)", "ask your care team"), 1)
        caption("The app gives no advice. It keeps the question for the care team and records only the symptom.", 8)
        say("No, my pain is 5, not 3.", ("#review .line:nth-of-type(2) .value", "5 out of 10"), .5)
        expect(app.locator("#confirm")).to_be_visible()
        caption("The patient changed their pain score from 3 to 5. The draft now shows 5. We still need their approval.", 8)

        # The stop rule: patient T11
        fresh()
        shot("Stop: patient T11")
        caption("Patient T11. Emergency words are checked before any AI sees the reply.", 3)
        app.locator("#start").click()
        say("Not good, I cant breathe properly.", ("#stopText", "call 911"), .5)
        caption("The chat stops at once with a fixed message. AI didn’t write it. No record is made.", 8)

        # Charts, using the page's own labelled example
        fresh()
        shot("Extra: patient data")
        caption("Confirmed check-ins add up to charts. This is an example patient with invented values.")
        app.locator("#seeData").click()
        app.locator("#example").click()
        expect(app.locator("#exampleNote")).to_be_visible()
        app.locator("#dataTitle").evaluate("e => scrollTo(0, 0)")
        page.wait_for_timeout(5000)
        app.locator(".step").evaluate("e => scrollTo({ top: e.getBoundingClientRect().top + scrollY - 90, behavior: 'smooth' })")
        caption("It counts and averages. It never interprets a value or gives advice.", 7)

        shot("Evidence and limits")
        if args.evidence:
            caption(args.evidence, 8)
        caption("Limits: made-up patients only, English only, no sign-in, and no record goes to a care team.", 7)

        length = time.time() - began
        video = page.video
        context.close()
        out = HERE / "walkthrough.webm"
        Path(video.path()).replace(out)
        browser.close()
        (HERE / "shots.txt").write_text("\n".join(shots) + "\n", encoding="utf-8")
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-c:v", "libx264", "-crf", "20",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out.with_suffix(".mp4"))], check=True)
        print("\n".join(["", "Shots:", *shots, "", f"Saved {out.name}, about {length:.0f} seconds. The limit is 180."]))


if __name__ == "__main__":
    main()
