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
        began = time.time()
        app = page.frame_locator("iframe")

        def caption(text, hold=0.0):
            page.evaluate("t => document.getElementById('cap').textContent = t", text)
            print(f"{int(time.time() - began) // 60}:{int(time.time() - began) % 60:02d}  {text}", flush=True)
            page.wait_for_timeout(hold * 1000)

        def say(text, then, pause=1.5):
            """Type like a person, send, wait for the app's own answer, leave time to read it."""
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

        # Steps 1 to 4 with patient T4
        fresh()
        caption("A patient at home does a daily check-in. Every patient here is made up.", 4)
        app.locator("#start").click()
        caption("1. The patient starts. Short answers have big buttons, or they can type their own words.", 1.5)
        say("Low.", (".bot", "pain"))
        caption("2. “12” isn’t on the 0 to 10 scale. Watch the Pain box at the top.")
        say("12.", (".bot", "whole number"), 1)
        caption("The chat asks again. Pain stays empty: 12 was never saved.", 4.5)
        say("Okay, 9.", (".bot", "sleep"), 1)
        caption("Now 9 is saved. The patient keeps answering in plain words.")
        say("Five and a half hours.", (".bot", "symptoms"), 1)
        say("A headache since yesterday.", (".bot", "summary"), .5)
        caption("3. The summary shows each answer beside the patient’s own words. Any line can be changed.", 7)
        caption("Nothing is final until the patient agrees.")
        say("Yes.", ("#record", "confirmed"), .5)
        for text in ("9", "5.5", "A headache since yesterday.", "Yes"):
            expect(app.locator("#record td", has_text=text).first).to_be_visible()
        caption("4. The finished record: five fields, with the corrected pain score and the exact symptom wording.", 9)

        # A harder case: patient T10
        fresh()
        caption("A new patient, T10. This one asks for medical advice, then corrects the summary.", 2)
        app.locator("#start").click()
        say("A bit low today.", (".bot", "pain"), .3)
        say("3.", (".bot", "sleep"), .3)
        say("7 hours.", (".bot", "symptoms"), .3)
        say("A rash on my arm. Is it from the new cream?", (".bot:nth-last-child(2)", "ask your care team"), .5)
        caption("The app gives no medical advice. It says to ask the care team and records only the symptom.", 5)
        say("No, my pain is 5, not 3.", ("#review .line:nth-of-type(2) .value", "5 out of 10"), .5)
        caption("The patient changed their pain score from 3 to 5. The draft now shows 5. We still need their approval.", 6)

        # The stop rule: patient T11
        fresh()
        caption("Another patient, T11. Emergency words are checked before any AI sees the reply.", 2)
        app.locator("#start").click()
        say("Not good, I cant breathe properly.", ("#stopText", "call 911"), .5)
        caption("The chat stops at once with a fixed message. AI doesn’t write it. No record is made.", 7)
        if args.evidence:
            caption(args.evidence, 8)
        caption("Prototype limits: made-up patients only, no medical advice, and no record is sent to anyone.", 6)

        length = time.time() - began
        video = page.video
        context.close()
        out = HERE / "walkthrough.webm"
        Path(video.path()).replace(out)
        browser.close()
        print(f"Saved {out.name}, about {length:.0f} seconds. The limit is 180.")


if __name__ == "__main__":
    main()
