"""Everything the chat says, except the fixed safety messages in safety.py.

People wrote these lines and the AI never does, so the chat can be warm without any
risk of medical advice. To change how it sounds, edit this file only.

- A list means "pick one", so a patient who checks in every day doesn't read the same line.
- Exclamation marks are for good or everyday moments. calm() removes them when the
  patient has just told us today is hard.
- The page's buttons already explain the pain scale, so the chat doesn't explain it again.
- Keep the words "pain", "sleep", "symptoms", "summary" and "whole number" in their
  lines, because recording/record.py waits for them.
"""
import random

GREETING = ("Hi there, thanks for checking in! If you have a patient number, you can type it first. "
            "So, how are you feeling today?")
WELCOME_BACK = "Welcome back! It’s good to hear from you again. "
NEW_PATIENT = "It’s so nice to meet you! I’ll remember this check-in for next time. "

QUESTIONS = {
    "mood": "How are you feeling today?",
    "pain": "How’s your pain right now, from 0 to 10?",
    "sleep_hours": "How many hours of sleep did you get last night? A rough guess is fine.",
    "symptoms": "Any symptoms today, like an ache or a cough? Just tell me in your own words.",
}
RETRY = {
    "mood": ["I want to be sure I get this right. Would you say very low, low, okay, good or very good? You can also say skip.",
             "Let me ask that another way. Is today very low, low, okay, good or very good? It’s fine to skip this one too."],
    "pain": ["I want to be sure I get this right. If you had to pick one whole number, what would it be? You can also say skip.",
             "Pain can be hard to put a number on. Which whole number feels closest? It’s fine to skip this one too."],
    "sleep_hours": ["No need to be exact. About how many hours of sleep did you get in total? You can also say skip.",
                    "Your best guess is plenty. Roughly how many hours of sleep was it? It’s fine to skip this one too."],
    "symptoms": ["Could you tell me a bit more about what’s bothering you? Your own words are perfect, or you can say skip.",
                 "I’d like to get this down properly. What symptoms have you noticed today? It’s fine to skip this one too."],
}
OFF_SCALE = {
    "pain": ["The scale only goes up to 10. Which whole number feels closest? You can also say skip.",
             "It sounds like a lot, but 10 is the highest I can write down. Which whole number fits best? It’s fine to skip this one too."],
    "sleep_hours": "That’s more hours than there are in a day! About how many hours of sleep did you get? You can also say skip.",
}

LEFT_BLANK = ["No problem at all, we can leave that one.", "That’s completely fine, we’ll skip it."]
NO_SYMPTOMS = ["Okay, good to know!", "Alright, nothing to add there!"]
STILL_THERE = "Thanks for telling me. I’m sorry it’s still bothering you."
CHANGED = ["Got it, I’ve changed that for you!", "All fixed! Thanks for catching that."]
UNCHANGED = "Your summary is unchanged. Which answer should I change, and what should it be?"
WHICH_ONE = "No problem! Which answer would you like to change?"
REVIEW = "Here’s your summary. Did I get everything right? If not, just tell me what to change."
FINISHED = ["You’re all done, and your answers are confirmed. Thanks for checking in today, and take care!",
            "That’s everything, and your answers are confirmed. Thank you for taking the time today. Take care!"]


def thanks(topic, value):
    """A short, kind reply to an answer. It never comments on health."""
    if topic == "mood":
        if value <= 2:
            return ["I’m sorry today’s a hard one. Thank you for telling me.", "I’m sorry you’re feeling low. I’m glad you checked in."]
        return (["Thanks for letting me know!", "Okay, thanks for sharing that!"] if value == 3
                else ["I’m so glad to hear that!", "That’s lovely to hear!"])
    if topic == "pain":
        if value == 0:
            return ["No pain, I’m glad to hear it!", "I’m really glad you’re not in pain!"]
        return (["I’m so sorry, that sounds really tough.", "I’m sorry you’re in that much pain."] if value >= 7
                else ["Okay, I’ve noted that.", "Understood, I’ve written that down."])
    if topic == "sleep_hours":
        return ["Oh no, that sounds like a rough night.", "I’m sorry, that’s not much sleep."] if value < 5 else ["Got it, thanks!", "Perfect, thank you!"]
    return ["Thank you for telling me about that.", "Thanks for explaining that. I’ve written it down in your words."]


def pick(options, last=""):
    """One of the options, but not the one they have just read."""
    if isinstance(options, str):
        return options
    return random.choice([line for line in options if line not in last] or options)


def calm(line):
    return line.replace("!", ".")
