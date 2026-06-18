"""Lever ATS DOM selectors (jobs.lever.co)."""

LEVER_HOST = "jobs.lever.co"

APPLY_BUTTONS = [
    "a.postings-btn",
    "a.template-btn-apply",
    ".postings-btn-wrapper a",
    'a[href*="apply"]',
]

SUBMIT_BUTTONS = [
    'button[type="submit"]',
    "button.template-btn-submit",
    ".template-btn-submit",
]

STANDARD_INPUTS = {
    "name": ['input[name="name"]', '[data-qa="name-input"] input', "#name-input"],
    "email": ['input[name="email"]', 'input[type="email"]', '[data-qa="email-input"] input', "#email-input"],
    "phone": ['input[name="phone"]', '[data-qa="phone-input"] input', "#phone-input"],
    "location": ['input[name="location"]', '[data-qa="location-input"] input'],
    "org": ['input[name="org"]'],
    "urls[LinkedIn]": ['input[name="urls[LinkedIn]"]', 'input[name*="LinkedIn"]'],
    "urls[GitHub]": ['input[name="urls[GitHub]"]', 'input[name*="GitHub"]'],
    "urls[Portfolio]": ['input[name="urls[Portfolio]"]', 'input[name*="Portfolio"]'],
    "urls[Other]": ['input[name="urls[Other]"]'],
}

RESUME_INPUT = [
    'input[type="file"][name="resume"]',
    'input[type="file"]',
]

CUSTOM_QUESTION = ".application-question"
