"""Sort jobs into fields (Software, Data & AI, Sales, HR, ...) from title and department."""
import re

RULES_VERSION = "1"

FIELDS = {
    "software": "Software Engineering",
    "data": "Data & AI",
    "it": "IT & Infrastructure",
    "hardware": "Hardware & Automation",
    "product": "Product & Design",
    "pm": "Project & Program Management",
    "sales": "Sales & Business Development",
    "marketing": "Marketing & Communications",
    "support": "Customer Support & Success",
    "hr": "HR & Recruiting",
    "finance": "Finance & Legal",
    "operations": "Operations & Logistics",
    "other": "Other",
}
OTHER = "other"

_RULES: list[tuple[str, str]] = [
    ("data", r"data (scientist|engineer|analyst|architect|platform|product)|machine learning|\bml\b|\bmlops\b|"
             r"\bai\b.*\b(engineer|researcher|scientist|developer)|research scientist|deep learning|\bnlp\b|"
             r"computer vision|\bllm|analytics engineer|\bbi (developer|analyst|engineer)|business intelligence|"
             r"analityk danych|data science"),
    ("software", r"software|developer|programmer|programist|deweloper|devops|\bsre\b|site reliability|front-?end|"
                 r"back-?end|full[ -]?stack|\bios\b|android|mobile (engineer|developer)|web (engineer|developer)|"
                 r"\bqa\b|quality assurance|test(ing)? (engineer|automation|analyst)|\btester\b|\bsdet\b|embedded|"
                 r"firmware|engineering manager|tech(nical)? lead|\bcto\b|platform engineer|cloud engineer|"
                 r"security engineer|application (engineer|architect)|game (developer|programmer)|"
                 r"(staff|principal) engineer|software architect|solutions? (engineer|architect)|product engineer|"
                 r"forward deployed engineer|integration engineer|\bjava\b|python|\.net\b|golang|typescript|react|"
                 r"\bsde\b|\bsdm\b|\bsw (engineer|developer)|member of technical staff"),
    ("product", r"\bproduct (manager|owner|lead|director|analyst|ops|operations|management)|designer|\bux\b|"
                r"\bui\b|user research|projektant|\bvp,? product|head of product"),
    ("it", r"\bit (support|specialist|manager|administrator|engineer|technician|analyst|operations)|help ?desk|"
           r"service desk|\bsystems? (administrator|engineer)|sysadmin|\bnetwork\b|infrastructure|"
           r"database administrator|\bdba\b|security (analyst|operations)|\bsoc\b|desktop support|"
           r"administrator system|informatyk|administrator sieci"),
    ("hr", r"recruit|talent (acquisition|partner|community|sourc)|\bhr\b|human resources|\bpeople\b|payroll|"
           r"rekrut|kadr|\bhrbp\b|learning (and|&) development|employee relations|compensation|benefits"),
    ("finance", r"counsel|lawyer|legal|paralegal|attorney|compliance|accountant|accounting|controller|\btax\b|"
                r"treasury|audit|financ|\bfp&a\b|billing|księgow|ksiegow|prawn|radca|płac|\bcredit\b"),
    ("support", r"(customer|client) (support|service|success|experience|care)|support (specialist|agent|representative|"
                r"engineer|analyst)|technical support|success manager|onboarding (specialist|manager)|enablement|"
                r"obsług[ai] klienta|obslug[ai] klienta|call cent|doradca klienta|konsultant"),
    ("sales", r"sales|account (executive|manager|director)|business development|\bbdr\b|\bsdr\b|partnerships?|"
              r"renewals|revenue|revops|\bgtm\b|go-to-market|commercial|key account|pre-?sales|"
              r"channel (manager|partner)|deal desk|handlow|sprzeda|przedstawiciel|client partner|alliances?|vertrieb"),
    ("marketing", r"marketing|brand|content|\bseo\b|\bsem\b|communications|copywrit|social media|"
                  r"public relations|\bpr\b|campaign|\bcrm\b|\bevents?\b|community manager|growth|influencer"),
    ("pm", r"project manager|program(me)? manager|scrum master|delivery manager|agile coach|\bpmo\b|"
           r"kierownik projektu"),
    ("it", r"(?-i:\bIT\b)|\bnoc\b"),
    ("hardware", r"electrical|electronic|mechanical|hardware|automation|automatyk|\bplc\b|scada|\bbms\b|hvac|"
                 r"controls? engineer|field (service )?engineer|commissioning|process engineer|"
                 r"manufacturing engineer|robotic|mechatronic|instrumentation|elektry|mechanik|utrzymani[ae] ruchu|"
                 r"r&d engineer|test engineer|technician|welder|welding|technik"),
    ("operations", r"operations|logistic|logisty|warehouse|magazyn|supply|procurement|purchas|buyer|zakup|"
                   r"zaopatrz|driver|kierowca|courier|kurier|fulfil|inventory|shipping|spedyt|planner|dispatch|"
                   r"fleet|facilit|office (manager|administrator|assistant)|administrative|assistant|asystent|"
                   r"produkcj|production|quality (inspector|control)|\brisk\b|\bcontracts?\b"),
    ("product", r"\bproduct\b|\bdesign\b"),
]
_BROAD: list[tuple[str, str]] = [
    ("software", r"engineer|inżynier|inzynier|architect|technolog|\bit\b|\bai\b|\btech\b"),
]

_SPECIFIC = [(field, re.compile(pattern, re.I)) for field, pattern in _RULES]
_GENERAL = [(field, re.compile(pattern, re.I)) for field, pattern in _BROAD]


def _match(text: str | None, rules=_SPECIFIC) -> str | None:
    if not text:
        return None
    for field, pattern in rules:
        if pattern.search(text):
            return field
    return None


def classify_job(title: str | None, department: str | None = None) -> str:
    """The job's field code (a key of FIELDS); OTHER when nothing matches."""
    return (_match(title) or _match(department) or _match(title, _GENERAL) or _match(department, _GENERAL)
            or OTHER)


def fields_for_roles(roles: list[str]) -> list[str]:
    """Fields to suggest for a list of target job titles (e.g. from a CV)."""
    found = []
    for role in roles:
        field = classify_job(role)
        if field != OTHER and field not in found:
            found.append(field)
    return found
