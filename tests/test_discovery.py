from __future__ import annotations

from gc_lead_engine.models import AgentPolicy, HomepageResolution, Institution
from gc_lead_engine.tools.discovery import (
    deep_probe_excluded_url,
    discover_candidate_pages,
    score_candidate_url,
)
from gc_lead_engine.tools.url_utils import normalize_url, same_site, site_root


def test_url_normalization_and_site_root() -> None:
    assert normalize_url("Example.ac.uk/") == "https://example.ac.uk"
    assert normalize_url("/international", base_url="https://example.ac.uk") == (
        "https://example.ac.uk/international"
    )
    assert normalize_url("mailto:support@international.example.ac.uk") == ""
    assert site_root("https://www.department.example.ac.uk/path") == "example.ac.uk"
    assert same_site("https://staff.example.ac.uk/people", "https://www.example.ac.uk")


def test_score_candidate_url_prefers_international_contact_pages() -> None:
    good = score_candidate_url("https://example.ac.uk/international-partnerships/contact")
    bad = score_candidate_url("https://example.ac.uk/privacy/cookies")

    assert good > bad
    assert good >= 0.6


def test_score_candidate_url_prioritizes_international_research_development_pages() -> None:
    url = "https://example.ac.uk/international-research-development/funding-opportunities/rdica"

    assert score_candidate_url(url) >= 0.6


def test_deep_probe_excludes_business_and_research_partnership_pages_only_in_deep_probe() -> None:
    url = "https://example.ac.uk/business/collaborate-with-us/knowledge-transfer-partnership"

    assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
    assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_excludes_international_student_support_pages_only_in_deep_probe() -> None:
    urls = [
        "https://example.ac.uk/international/english-language-support",
        "https://example.ac.uk/international/planning-your-travel/international-orientation-programme",
        "https://example.ac.uk/international-policing-and-public-protection-research-institute",
    ]

    for url in urls:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_excludes_sports_performance_pages_only_in_deep_probe() -> None:
    urls = [
        "https://example.ac.uk/met-sport/performance-sport/performance-programme-contacts",
        "https://example.ac.uk/why-bu/sportbu/about-sportbu/our-partners",
    ]

    for url in urls:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_excludes_finance_and_academic_quality_governance_pages_only_in_deep_probe() -> (
    None
):
    urls = [
        "https://example.ac.uk/international-students/my-finances",
        "https://example.ac.uk/aqs/codes-of-practice/collaborative-partnerships",
        "https://staff.example.ac.uk/professional-services/academic-quality-services/collaborative-partnerships",
        "https://example.ac.uk/about-us/teaching/academic-development-and-quality/quality-management/collaborations-partnerships-at-ntu",
        "https://example.ac.uk/about/values-vision-strategy/partnerships/school-partnerships",
    ]

    for url in urls:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_excludes_cross_institution_hardcoded_guess_paths_only_in_deep_probe() -> None:
    urls = [
        "https://example.ac.uk/about-brookes/partnerships/teaching-partnerships",
        "https://example.ac.uk/about-rau/partners/global-partners/the-international-office",
        "https://example.ac.uk/study-with-us/international/countries/welcome-pakistan",
        "https://example.ac.uk/mathematics-for-ai-in-real-world-systems/partnerships",
        "https://example.ac.uk/centre-for-sustainable-soils/about-us/partnerships",
    ]

    for url in urls:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_excludes_student_admin_and_subject_drift_pages_only_in_deep_probe() -> None:
    urls = [
        "https://example.ac.uk/forms/contact-us-enquiry",
        "https://example.ac.uk/international/pre-sessional",
        "https://example.ac.uk/research/research-integrity/contact-us",
        "https://example.ac.uk/research/centres-and-institutes/physical-literacy/contact-us",
        "https://example.ac.uk/research/institutes-centres/centre-for-international-law-globalisation",
        "https://example.ac.uk/research/research-impact/research-excellence-framework",
        "https://example.ac.uk/research/research-environment/researcher-development-concordat",
        "https://example.ac.uk/research/research-environment/research-and-innovation-development-programme",
        "https://example.ac.uk/study/degree-apprenticeships/contact-us",
        "https://example.ac.uk/som/executive-development/contact-us",
        "https://example.ac.uk/som/press/new-international-partnership-to-benefit-mba-students",
        "https://example.ac.uk/Page%20not%20found?item=%2finternational%2fcontact-us",
        "https://example.ac.uk/international/agent-hub",
        "https://example.ac.uk/international/international-agents",
        "https://example.ac.uk/international/visas-and-immigration",
        "https://example.ac.uk/international/driving-in-the-uk",
        "https://example.ac.uk/clearing/confused-about-clearing/how-to-contact-us-during-clearing",
        "https://example.ac.uk/business/apprenticeships/contact-us",
        "https://example.ac.uk/about-us/education-development-service/telt/contact-us",
        "https://example.ac.uk/about-us/schools-and-colleges/widening-participation/partnerships",
        "https://example.ac.uk/business/recruitment/placements-internships",
        "https://example.ac.uk/botanical-gardens",
        "https://example.ac.uk/about-us/edgbaston-cricket",
        "https://example.ac.uk/international/once-youre-here/student-services",
        "https://example.ac.uk/international/go-abroad-at-bcu/how-to-apply",
        "https://example.ac.uk/study/fees-funding/international-fees-funding/international-scholarships",
        "https://example.ac.uk/study/fees-funding/international-fees-funding/funding-north-americans/federal-loan-guidance",
        "https://example.ac.uk/work-with-us/jobs",
        "https://example.ac.uk/legal/privacy",
        "https://example.ac.uk/about/news/2026/example-story",
        "https://example.ac.uk/postgraduate-taught/meet-us",
        "https://example.ac.uk/postgraduate-research",
        "https://howto.example.ac.uk/contact-us",
        "https://example.ac.uk/international-students/global-village",
        "https://example.ac.uk/blogs/school-of-health/2025/06/forging-international-partnerships",
        "https://example.ac.uk/blogs/student-blog-squad/global-engagement-officer",
        "https://example.ac.uk/search?query=Dr+Example+Director+for",
        "https://example.ac.uk/search",
        "https://example.ac.uk/som/people/professor-example",
        "https://example.ac.uk/about/staff/ana-pedro-chadburn",
        "https://example.ac.uk/staff",
        "https://example.ac.uk/people",
        "https://example.ac.uk/funding/funding-opportunities/masters-loan-from-student-finance-england",
        "https://example.ac.uk/discover/your-student-experience/accommodation/contact-us",
        "https://example.ac.uk/contact-us/key-contacts",
        "https://example.ac.uk/contact-us/contact-us",
        "https://example.ac.uk/about-us/contact-us/social/tiktok",
        "https://example.ac.uk/about-us/contact-us/social/instagram-international",
        "https://example.ac.uk/about/contact-us/complaints",
        "https://example.ac.uk/about/university-collections/contact-us",
        "https://example.ac.uk/student-life/welcome/contact-us",
        "https://example.ac.uk/visit-us/open-days",
        "https://example.ac.uk/discover/student-support/health-and-wellbeing/counselling/contact-us",
        "https://example.ac.uk/undergraduate/applying-to-essex",
        "https://example.ac.uk/student/fees/how-to-pay-your-fees",
        "https://example.ac.uk/student/emergencies",
        "https://example.ac.uk/studentfutures/start-up-hub/contact-us",
        "https://example.ac.uk/phonebook",
        "https://example.ac.uk/subjects/international-relations",
        "https://example.ac.uk/admissions/english-language-requirements",
        "https://example.ac.uk/governance-and-strategy/un-global-compact",
        "https://example.ac.uk/international/immigration-and-visas",
        "https://example.ac.uk/immigration/enquiry",
        "https://example.ac.uk/visa-advice",
        "https://example.ac.uk/current-students/student-voices/item/13/saeed",
        "https://example.ac.uk/current-students/student-referral-scheme",
        "https://example.ac.uk/current-students/library-and-resources",
        "https://example.ac.uk/library-about-us/contact-us",
        "https://example.ac.uk/library-about-us/printed-book-locations/320-329-politics-and-international-relations",
        "https://example.ac.uk/about-us/contact-us/maps-and-directions",
        "https://example.ac.uk/current-students/course-handbooks",
        "https://example.ac.uk/current-students/college-calendar",
        "https://example.ac.uk/current-students/student-records",
        "https://example.ac.uk/courses/all-courses/item/17/ba-hons-international-hospitality-management",
        "https://example.ac.uk/admissions/open-days",
        "https://example.ac.uk/admissions/how-to-apply",
        "https://example.ac.uk/admissions/fees-and-finance",
        "https://example.ac.uk/admissions/digital-prospectus",
        "https://example.ac.uk/study/order-a-digital-prospectus",
        "https://example.ac.uk/admissions/course-application-form",
        "https://example.ac.uk/admissions/campus-tour",
        "https://example.ac.uk/admissions/agents",
        "https://example.ac.uk/contact-us/contact-us?highvis",
        "https://example.ac.uk/contact-us/contact-us?lowvis",
        "https://example.ac.uk/terms-of-use",
        "https://example.ac.uk/privacy-policy",
        "https://example.ac.uk/cookie-usage",
        "https://example.ac.uk/5/cookie-usage",
        "https://example.ac.uk/logins",
        "https://example.ac.uk/sitemap",
        "https://example.ac.uk/study/International/local-representatives-near-you.aspx",
        "https://example.ac.uk/study/International/country-specific-information/nigeria.aspx",
        "https://example.ac.uk/study/international/your-country",
        "https://example.ac.uk/study/international-students/your-country/pakistan",
        "https://example.ac.uk/goglobal/outbound/year-abroad-opportunities/visa",
        "https://example.ac.uk/courses/free-maths-and-english-courses",
        "https://example.ac.uk/about-us/policies",
        "https://example.ac.uk/about-us/our-campus",
        "https://example.ac.uk/about-us/history",
        "https://example.ac.uk/about-us/governance",
        "https://example.ac.uk/attack-trial/contact-us/contact.page",
        "https://example.ac.uk/student-life/new-students-guide/international-prearrival-guide",
        "https://example.ac.uk/student-life/international-students/student-route-visa/new-students",
        "https://example.ac.uk/student-life/international-referral-programme/t-c",
        "https://example.ac.uk/student-life/international-referral-programme",
        "https://example.ac.uk/contextual-admissions",
        "https://example.ac.uk/form/Ask-A-Question",
        "https://example.ac.uk/research/rural-economy/international-journal-rural-development",
        "https://example.ac.uk/research/equine-science/horse-rider-partnership-research-collaboration-loughborough-university",
        "https://example.ac.uk/collaborate/our-partnerships",
        "https://example.ac.uk/study/international-students/tuition-fees",
        "https://example.ac.uk/study/international-students/funding/scholarships",
        "https://example.ac.uk/study/international-students/how-to-apply",
        "https://example.ac.uk/study/international-students/how-to-apply/application-deadlines",
        "https://example.ac.uk/study/international-students/international-college-portsmouth",
        "https://example.ac.uk/study/international-students/courses/english-for-specific-purposes",
        "https://example.ac.uk/study/international-students/courses/bespoke-continuing-professional-development-cpd-programmes",
        "https://example.ac.uk/study/international-students/london-pathway-college",
        "https://example.ac.uk/study/virtual-experiences",
        "https://example.ac.uk/study/undergraduate",
        "https://example.ac.uk/study/subject-area",
        "https://example.ac.uk/study/studying-online-by-distance-learning",
        "https://example.ac.uk/study/short-courses-and-cpd",
        "https://example.ac.uk/study/schools-and-colleges",
        "https://example.ac.uk/study/professional-and-flexible-learning",
        "https://example.ac.uk/study/our-icp-foundation-year-courses",
        "https://example.ac.uk/study/courses/undergraduate/ba-hons-international-relations-and-politics",
        "https://example.ac.uk/study/undergraduate/contact-us",
        "https://example.ac.uk/guidance-and-support/student-it-support/contact-it-support",
        "https://example.ac.uk/it-support/student-it-support/contact-it-support",
        "https://example.ac.uk/about-us/structure-and-governance/our-people/university-executive-board",
        "https://example.ac.uk/about-us/structure-and-governance/our-people",
        "https://example.ac.uk/study/open-days/undergraduate-open-days",
        "https://example.ac.uk/study/open-days",
        "https://example.ac.uk/study/international-students/starting-at-portsmouth",
        "https://example.ac.uk/study/international-students/order-an-international-prospectus",
        "https://example.ac.uk/study/international-students/meet-us",
        "https://example.ac.uk/international-advice-service",
        "https://example.ac.uk/international-advice-service/friends-community",
        "https://example.ac.uk/guides/guidance-scams-international-students",
        "https://example.ac.uk/guides/pay-your-tuition-fees-international",
        "https://example.ac.uk/collections/international-students",
        "https://example.ac.uk/subjects/english-international-students",
        "https://example.ac.uk/undergraduate/philosophy-international-relations",
        "https://example.ac.uk/visiting-study-abroad/exchange/partners",
        "https://example.ac.uk/about/our-people",
        "https://example.ac.uk/article-tags/global-protect",
        "https://example.ac.uk/article-categories/printing",
        "https://example.ac.uk/knowledge-base/general-printing-information",
        "https://example.ac.uk/courses",
        "https://example.ac.uk/medicine/open-days-and-events/medicafe",
        "https://example.ac.uk/medicine/your-stories",
        "https://example.ac.uk/about/how-to-find-us",
        "https://example.ac.uk/about/our-partners",
        "https://example.ac.uk/about/equality-diversity-and-inclusion/athena-swan",
        "https://example.ac.uk/research/spotlights/immunology-and-infection",
        "https://example.ac.uk/research/stories/world-leading-trial-offers-hope",
        "https://example.ac.uk/staff-and-students/student-support",
        "https://example.ac.uk/beckett-sport/contact-us",
        "https://example.ac.uk/beckettfood/contact-us",
        "https://example.ac.uk/sustainability/contact-us",
        "https://example.ac.uk/sustainability/sustainable-essex-programme",
        "https://example.ac.uk/som/expertise/sustainability/contact-us",
        "https://example.ac.uk/library/contact/contact-subject-librarians",
        "https://example.ac.uk/contact-us/find-us",
        "https://example.ac.uk/about/professional-services/student-academic-and-corporate-services/policy-and-planning/contact-us",
        "https://example.ac.uk/international-students/international-arrival-guide/global-arrival",
        "https://example.ac.uk/international/preparing-for-the-uk/meet-and-greet-service",
        "https://example.ac.uk/international/sign-up-for-messages",
        "https://example.ac.uk/support/fees-and-finance/contact-us",
        "https://example.ac.uk/business-and-industry/contact-us",
        "https://example.ac.uk/goglobal/outbound/partner-universities",
        "https://example.ac.uk/goglobal/outbound/studentstories",
        "https://example.ac.uk/goglobal/outbound/terms",
        "https://example.ac.uk/goglobal/outbound/funding-and-finance",
        "https://example.ac.uk/goglobal/outbound/year-abroad-opportunities",
        "https://example.ac.uk/law/cplp/contact-us",
        "https://example.ac.uk/the-college/contact-us",
        "https://example.ac.uk/dylan-thomas-prize/contact-us-sudtp",
        "https://example.ac.uk/cultural-institute/contact-us-cultural-institute",
        "https://example.ac.uk/it-services/help",
        "https://example.ac.uk/international-students/get-in-touch",
        "https://example.ac.uk/international-students/scholarships",
        "https://example.ac.uk/international-students/course-fees-and-living-costs",
        "https://example.ac.uk/international/educational-representatives",
        "https://example.ac.uk/international/partnerships/frequently-asked-questions",
        "https://example.ac.uk/international/partnerships/study-online-with-upgrad",
        "https://example.ac.uk/student/travel-and-transport/sustainable-transport-initiatives",
        "https://example.ac.uk/work-for-us",
        "https://example.ac.uk/goglobal/outbound/parents",
        "https://example.ac.uk/goglobal/outbound/get-ready",
        "https://example.ac.uk/business/maritime-knowledge-hub",
        "https://example.ac.uk/library/library-hours",
        "https://example.ac.uk/library/library-contact",
        "https://example.ac.uk/life/colchester-campus",
        "https://example.ac.uk/international/immigration-and-international-students-advice/student-travel-guide",
        "https://example.ac.uk/international/how-to-pay",
        "https://example.ac.uk/school-of-education-and-social-policy/contact-us",
        "https://example.ac.uk/terms-and-conditions",
        "https://example.ac.uk/student-information/international-students/managing-your-money",
        "https://example.ac.uk/student/advice-and-support",
        "https://example.ac.uk/contact-us-1/contact-us",
        "https://example.ac.uk/wales-and-the-world/wales-and-the-world-contact-us",
        "https://example.ac.uk/studying-sport-and-exercise-nutrition-as-an-international-student",
        "https://example.ac.uk/international-students/request-a-prospectus",
        "https://example.ac.uk/international-students/dbs-checks",
        "https://example.ac.uk/study-abroad/beckett-students/where-can-i-travel-to-study-abroad",
        "https://example.ac.uk/research/the-retail-institute",
        "https://example.ac.uk/staffsite",
        "https://example.ac.uk/student-information",
        "https://example.ac.uk/study/cpd",
        "https://example.ac.uk/sport/facilities/sports-hall",
        "https://example.ac.uk/sport/membership",
        "https://example.ac.uk/student/values/student-charter",
        "https://example.ac.uk/students/contact/default.aspx",
        "https://example.ac.uk/students/contact/report-concern.aspx",
        "https://example.ac.uk/sustainability",
        "https://example.ac.uk/subjects",
        "https://example.ac.uk/blog/posts/2025/06/24/connecting-our-community",
        "https://example.ac.uk/study-online",
        "https://example.ac.uk/schools-and-colleges",
        "https://example.ac.uk/research/showcase",
        "https://example.ac.uk/research/recognition/ref-results",
        "https://example.ac.uk/gdpr/default.aspx",
        "https://example.ac.uk/wivenhoe-park",
        "https://example.ac.uk/arena",
        "https://example.ac.uk/international/a-to-z-of-countries",
        "https://example.ac.uk/international/a-to-z-of-countries/south-korea",
        "https://example.ac.uk/som/funding/international-scholarships",
        "https://example.ac.uk/working-at-cranfield",
        "https://example.ac.uk/business/choose-cranfield",
        "https://example.ac.uk/business/develop-your-people",
        "https://example.ac.uk/international/immigration-and-international-students-advice",
        "https://example.ac.uk/international/immigration-and-international-students-advice/contact-us",
        "https://example.ac.uk/international/immigration-and-international-students-advice/immigration-advice/schengen-visas",
        "https://example.ac.uk/international/fees-scholarships/international-scholarships",
        "https://example.ac.uk/international/welcome/study-uk",
        "https://example.ac.uk/international/welcome/student-life-and-support",
        "https://example.ac.uk/international/welcome/employability",
        "https://example.ac.uk/global/apply",
        "https://example.ac.uk/global/apply/msat",
        "https://example.ac.uk/global/student-reviews",
        "https://example.ac.uk/global/study-abroad/advisers",
        "https://example.ac.uk/global/study-abroad/blog",
        "https://example.ac.uk/global/study-abroad/dates",
        "https://example.ac.uk/global/study-abroad/fees",
        "https://example.ac.uk/global/study-abroad/guidance",
        "https://example.ac.uk/global/study-abroad/welcome",
        "https://example.ac.uk/global/study-abroad/modules/derry-londonderry",
        "https://example.ac.uk/global/study-abroad/modules/coleraine",
        "https://example.ac.uk/global/pre-arrival",
        "https://example.ac.uk/global/buddyscheme/findyourbuddy",
        "https://webservices.example.ac.uk/modules/search/search/txt_Module_Code_Search/COM112/hModuleCode/COM112/crn/57137",
        "https://example.ac.uk/international/contact-us/request-a-call",
        "https://example.ac.uk/international/contact-us/enroly",
        "https://example.ac.uk/international/contact-us/refer",
        "https://example.ac.uk/international/application-toolkit",
        "https://example.ac.uk/international/application-process",
        "https://example.ac.uk/international/why-birmingham",
        "https://example.ac.uk/international/your-application/english-language-and-english-tests/accepted-qualifications",
        "https://example.ac.uk/international/undergraduate",
        "https://example.ac.uk/international/postgraduate",
        "https://example.ac.uk/international/brochure/international-guide",
        "https://example.ac.uk/about-us/contact-details/contact-admissions/existing-student",
        "https://example.ac.uk/about-us/contact-details/contact-admissions",
        "https://example.ac.uk/student-info/how-to-apply/admissions-faq/i-havent-applied-faqs",
        "https://example.ac.uk/student-info/how-to-apply/admissions-faq/i-have-applied-faqs",
        "https://example.ac.uk/student-info/how-to-apply/admissions-faq/enrolment-faqs",
        "https://example.ac.uk/about-us/contact-details/course-enquiries-form",
        "https://example.ac.uk/student-info/how-to-apply/partnership-agreement",
        "https://example.ac.uk/international/your-application/how-to-apply",
        "https://example.ac.uk/international/your-application/english-language-and-english-tests",
        "https://example.ac.uk/international/your-application/accepting-your-offer",
        "https://example.ac.uk/international/why-study-here/our-focus-on-employability",
        "https://example.ac.uk/international/why-study-here/life-in-birmingham",
        "https://example.ac.uk/international/why-study-here/the-student-experience",
        "https://example.ac.uk/international/preparing-for-the-uk/getting-your-visa",
        "https://example.ac.uk/international/prospectus",
        "https://example.ac.uk/international/degree-preparation-courses",
        "https://example.ac.uk/international/applying-to-essex",
        "https://example.ac.uk/documents/admissions/englishInternational.pdf",
        "https://example.ac.uk/documents/admissions/englisheu.pdf",
        "https://example.ac.uk/undergraduate",
        "https://example.ac.uk/student",
        "https://example.ac.uk/scholarships",
        "https://example.ac.uk/study-abroad",
        "https://example.ac.uk/study-abroad/international-student-exchange-program-(isep)",
        "https://example.ac.uk/study-abroad/essex-students/how-to-apply",
        "https://example.ac.uk/international/visas-and-pre-arrival",
        "https://example.ac.uk/international/visas-and-pre-arrival/working-in-the-uk",
        "https://example.ac.uk/international/visas-and-pre-arrival/visa-applications",
        "https://example.ac.uk/international/visas-and-pre-arrival/entering-the-uk",
        "https://example.ac.uk/international/visas-and-pre-arrival/credibility-interviews",
        "https://intadvice.example.ac.uk",
        "https://example.ac.uk/tours",
        "https://example.ac.uk/study/postgraduate-degrees",
        "https://example.ac.uk/study/a-new-way-to-learn",
        "https://example.ac.uk/study",
        "https://example.ac.uk/international/welcome",
        "https://example.ac.uk/student-life",
        "https://example.ac.uk/stem/stem-development",
        "https://example.ac.uk/services",
        "https://example.ac.uk/research",
        "https://example.ac.uk/medicine",
        "https://example.ac.uk/about",
        "https://example.ac.uk/medicine/international-student-experience",
        "http://blackboard.example.ac.uk",
        "https://hymsvle.example.ac.uk",
        "https://example.ac.uk/partners/talent-gateway",
        "https://example.ac.uk/our-research/partnerships",
        "https://example.ac.uk/international/visa-immigration-advice",
        "https://example.ac.uk/international/visa-immigration-advice/your-visa-responsibilities",
        "https://example.ac.uk/international/visa-immigration-advice/standard-visitor-visa",
        "https://example.ac.uk/international/visa-immigration-advice/right-study",
        "https://example.ac.uk/international/visa-immigration-advice/dependants",
        "https://example.ac.uk/study/campus-life/starting/international",
        "https://example.sharepoint.com/sites/trackmyfuture",
        "https://example.ac.uk/ukcem-launches-partnership-with-live-recruitment",
        "https://london.example.ac.uk/london-about-us/contact-us",
        "https://example.ac.uk/about-us/our-ambition/global-outlook",
        "https://example.ac.uk/admissions",
        "https://example.ac.uk/about-us",
        "https://example.ac.uk/about-us/partners-and-accreditations",
        "https://intranet.example.ac.uk/Pages/Home_Extra.aspx",
        "https://example.ac.uk/form/Ask-A-Question",
        "https://example.ac.uk/students",
        "https://example.ac.uk/stories",
        "https://example.ac.uk/short",
        "https://example.ac.uk/searching",
        "https://example.ac.uk/rankings",
        "https://example.ac.uk/postgraduate/research",
        "https://example.ac.uk/postgraduate/psychology-conversion",
        "https://example.ac.uk/postgraduate/law-general",
        "https://example.ac.uk/doctoral-academy",
        "https://example.ac.uk/admissionshelp",
        "https://example.ac.uk/international/enquiry-form",
        "https://example.ac.uk/about-us/corporate-information/partner-institutions/international-partnerships",
        "https://example.ac.uk/about-us/partnerships/ikon-gallery",
        "https://example.ac.uk/about-us/partnerships/birmingham-knowledge-quarter",
        "https://example.ac.uk/study/postgraduate/postgraduate-professional-placement",
        "https://example.ac.uk/study/postgraduate/join-our-mailing-list",
        "https://example.ac.uk/study/postgraduate/how-to-apply",
        "https://example.ac.uk/study/postgraduate",
        "https://example.ac.uk/study/order-a-guide-to-kingston-university",
        "https://example.ac.uk/study/online-courses",
        "https://example.ac.uk/study/graduation/certificates-and-transcripts",
        "https://example.ac.uk/study/graduation/ceremonies",
        "https://example.ac.uk/study/future-skills-for-your-studies",
        "https://example.ac.uk/study/foundation",
        "https://example.ac.uk/study/course-search",
        "https://example.ac.uk/study/short-course/academic-and-professional-english-skills",
        "https://example.ac.uk/research/research-degrees",
        "https://example.ac.uk/research/facilities",
        "https://example.ac.uk/experience/outreach-at-kingston-university",
        "https://example.ac.uk/experience/our-campuses/visit-the-right-campus",
        "https://example.ac.uk/experience/our-campuses/penrhyn-road",
        "https://example.ac.uk/experience/kingston-connect",
        "https://example.ac.uk/experience/adobe-creative-campus",
        "https://example.ac.uk/experience",
        "https://example.ac.uk/collaborate/volunteer",
        "https://example.ac.uk/collaborate/support-us/why-give-to-kingston-university",
        "https://example.ac.uk/collaborate/support-us",
        "https://example.ac.uk/cdn-cgi/l/email-protection",
        "https://example.ac.uk/welcome/international-students/support-services",
        "https://example.ac.uk/welcome/international-students/feel-at-home",
        "http://www.example.ac.uk/students/new/international/default.aspx",
        "https://example.ac.uk/student/it-services/support",
        "https://example.ac.uk/study/international-students/erasmus-and-european-exchange",
        "https://example.ac.uk/international/erasmus",
        "https://example.ac.uk/erasmus",
        "https://example.ac.uk/study/international-students/international-admissions-timeline",
        "https://example.ac.uk/admissions/international",
        "https://example.ac.uk/study/international-students/visas-immigration-and-cas/confirmation-of-acceptance-for-studies",
        "https://example.ac.uk/study/international-students/visas-immigration-and-cas",
        "https://example.ac.uk/study/international-students/pre-arrival-information",
        "https://example.ac.uk/study/international-students/english-language-programmes",
        "https://example.ac.uk/study/international-students/arriving-in-the-uk",
        "https://example.ac.uk/international/ug-direct-application",
        "https://example.ac.uk/international/agents",
        "https://example.ac.uk/experience/student-life/what-our-international-students-say",
        "https://example.ac.uk/study/welcome/enrolment",
        "https://example.ac.uk/study/welcome",
        "https://example.ac.uk/study/international-students/english-language-entry-requirements",
        "https://example.ac.uk/directory",
        "https://canvas.example.ac.uk",
        "https://experience.example.ac.uk",
    ]

    for url in urls:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_keeps_international_student_contact_page() -> None:
    assert not deep_probe_excluded_url(
        "https://example.ac.uk/study/international-students/contact-us",
        policy=AgentPolicy.deep_probe(),
    )


def test_deep_probe_keeps_bcu_useful_international_pages() -> None:
    retained = [
        "https://www.bcu.ac.uk/international/contact-us",
        "https://www.bcu.ac.uk/international/partnerships",
    ]

    for url in retained:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_keeps_useful_global_contact_pages() -> None:
    retained = [
        "https://example.ac.uk/global/contact",
        "https://example.ac.uk/global/global-partnerships",
        "https://example.ac.uk/global/study-abroad",
    ]

    for url in retained:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_keeps_medical_school_international_pages() -> None:
    assert not deep_probe_excluded_url(
        "https://example.ac.uk/medicine/international-students",
        policy=AgentPolicy.deep_probe(),
    )


def test_deep_probe_keeps_country_officer_pages() -> None:
    assert not deep_probe_excluded_url(
        "https://example.ac.uk/international-students/countries/singapore",
        policy=AgentPolicy.deep_probe(),
    )


def test_deep_probe_keeps_visiting_student_exchange_pages() -> None:
    retained = [
        "https://example.ac.uk/international/visiting-students",
        "https://example.ac.uk/international/visiting-students/study-abroad-programme",
        "https://example.ac.uk/international/visiting-students/exchange-programme",
    ]

    for url in retained:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_deep_probe_keeps_european_partnership_programme_pages() -> None:
    assert not deep_probe_excluded_url(
        "https://example.ac.uk/international/european-partnership-programme",
        policy=AgentPolicy.deep_probe(),
    )


def test_deep_probe_keeps_international_apply_questions_pages() -> None:
    assert not deep_probe_excluded_url(
        "https://example.ac.uk/international/welcome/apply-questions",
        policy=AgentPolicy.deep_probe(),
    )


def test_deep_probe_excludes_partner_profile_pages_but_keeps_contact_pages() -> None:
    excluded = [
        "https://example.ac.uk/global-connections/global-partnerships-map.page",
        "https://example.ac.uk/global-connections/global-partnerships/university-of-hamburg.page",
        "https://example.ac.uk/global-connections/global-partnerships/chinese-university-of-hong-kong.page",
    ]
    retained = [
        "https://example.ac.uk/international/global-partnerships",
        "https://example.ac.uk/international/global-partnerships/contact-us",
        "https://example.ac.uk/global-connections/global-partnerships/team.page",
        "https://example.ac.uk/global-connections/international-office-team.page",
    ]

    for url in excluded:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.seed())
        assert deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())
    for url in retained:
        assert not deep_probe_excluded_url(url, policy=AgentPolicy.deep_probe())


def test_score_candidate_url_prefers_italian_international_pages() -> None:
    good = score_candidate_url(
        "https://example.it/ateneo/rapporti-internazionali/coordinatori-di-area-per-linternazionalizzazione/"
    )
    bad = score_candidate_url("https://example.it/privacy/cookie")

    assert good > bad
    assert good >= 0.6


def test_score_candidate_url_penalizes_auth_shell_pages_with_relevant_redirects() -> None:
    url = (
        "https://idp.example.it/adfs/ls?wa=wsignin1.0"
        "&wctx=https%3A%2F%2Fintranet.example.it%2FPagine%2FProgrammaTeachingStaffMobility.aspx"
    )

    assert score_candidate_url(url) < 0.22


def test_discover_candidate_pages_adds_common_paths_and_homepage_links() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    html = """
    <html>
      <body>
        <a href="/international/partnerships">Global partnerships</a>
        <a href="https://other.example.com/contact">External contact</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(
        institution, homepage, AgentPolicy(max_pages=80), homepage_html=html
    )
    urls = {page.url for page in pages}

    assert "https://example.ac.uk/international" in urls
    assert "https://example.ac.uk/erasmus" in urls
    assert "https://example.ac.uk/international/partnerships" in urls
    assert "https://example.ac.uk/global-affairs/international-relations" in urls
    assert "https://example.ac.uk/global/contact" in urls
    assert "https://example.ac.uk/global/global-partnerships" in urls
    assert "https://example.ac.uk/study/international-students/meet-our-team" in urls
    assert "https://example.ac.uk/international/agents" in urls
    assert "https://example.ac.uk/global/contact-us" in urls
    assert "https://example.ac.uk/about-brookes/partnerships/teaching-partnerships" in urls
    assert "https://example.ac.uk/study/International/local-representatives-near-you.aspx" in urls
    assert (
        "https://example.ac.uk/study/International/country-specific-information/nigeria.aspx"
        in urls
    )
    assert "https://example.ac.uk/study/international/your-country" in urls
    assert "https://example.ac.uk/study/international-students/your-country/pakistan" in urls
    assert "https://example.ac.uk/study/international-students/your-country/saudi-arabia" in urls
    assert "https://example.ac.uk/study/international-students/your-country/other-countries" in urls
    assert "https://example.ac.uk/international/contact-us" in urls
    assert "https://example.ac.uk/study/study-abroad-and-exchanges/contact-us" in urls
    assert "https://example.ac.uk/study-abroad/contact-us" in urls
    assert "https://example.ac.uk/go-global/contact-us" in urls
    assert "https://example.ac.uk/goglobal/contact-us" in urls
    assert "https://example.ac.uk/study-with-us/international/countries/welcome-pakistan" in urls
    assert (
        "https://example.ac.uk/about/values-vision-strategy/partnerships/school-partnerships"
        in urls
    )
    assert (
        "https://example.ac.uk/about/values-vision-strategy/partnerships/school-partnerships/architecture-and-environment/industrial-advisory-board"
        in urls
    )
    assert (
        "https://example.ac.uk/about/values-vision-strategy/partnerships/school-partnerships/engineering/deti"
        in urls
    )
    assert (
        "https://example.ac.uk/about/values-vision-strategy/partnerships/school-partnerships/education-and-childhood"
        in urls
    )
    assert (
        "https://example.ac.uk/about/values-vision-strategy/mental-health-and-wellbeing/student-mental-health-partnerships-project"
        in urls
    )
    assert "https://example.ac.uk/business/academic-partnerships" in urls
    assert "https://example.ac.uk/mathematics-for-ai-in-real-world-systems/partnerships" in urls
    assert "https://example.ac.uk/centre-for-sustainable-soils/about-us/partnerships" in urls
    assert (
        "https://example.ac.uk/about-rau/partners/global-partners/the-international-office" in urls
    )
    assert "https://example.ac.uk/about-us/contact-us" in urls
    assert "https://example.ac.uk/ateneo/rapporti-internazionali" not in urls
    assert "https://other.example.com/contact" not in urls
    assert pages[0].score >= pages[-1].score


def test_discover_candidate_pages_adds_homepage_label_global_partnership_paths() -> None:
    institution = Institution(
        id="inst-1",
        name="London South Bank University",
        country_code="GB",
        homepage_url="https://www.lsbu.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.lsbu.ac.uk",
        resolved_url="https://www.lsbu.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=80))
    urls = {page.url for page in pages}

    assert "https://www.lsbu.ac.uk/international/lsbu-global-partnerships" in urls


def test_deep_probe_does_not_add_homepage_label_global_partnership_guesses() -> None:
    institution = Institution(
        id="inst-1",
        name="Swansea University",
        country_code="GB",
        homepage_url="https://www.swansea.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.swansea.ac.uk",
        resolved_url="https://www.swansea.ac.uk",
        confidence=0.9,
        method="test",
    )

    html = """
    <html>
      <body>
        <a href="/global/contact">Global contact</a>
        <a href="/global/global-partnerships">Global partnerships</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy.deep_probe(),
        homepage_html=html,
    )
    urls = {page.url for page in pages}

    assert "https://www.swansea.ac.uk/international/swansea-global-partnerships" not in urls
    assert "https://www.swansea.ac.uk/global/swansea-global-partnerships" not in urls


def test_deep_probe_drops_generic_heuristic_partnership_guesses_but_keeps_real_links() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="GB",
        homepage_url="https://www.example.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.example.ac.uk",
        resolved_url="https://www.example.ac.uk",
        confidence=0.9,
        method="test",
    )
    html = """
    <html>
      <body>
        <a href="/international/global-partnerships">Global partnerships</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy.deep_probe(),
        homepage_html=html,
    )
    by_url = {page.url: page for page in pages}

    assert by_url["https://www.example.ac.uk/global/global-partnerships"].source == "heuristic"
    assert "https://www.example.ac.uk/international-partnerships" not in by_url
    assert "https://www.example.ac.uk/partnerships" not in by_url
    assert (
        by_url["https://www.example.ac.uk/international/global-partnerships"].source
        == "homepage_link"
    )


def test_deep_probe_ranking_prioritizes_contact_pages_over_broad_information_pages() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="GB",
        homepage_url="https://www.example.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.example.ac.uk",
        resolved_url="https://www.example.ac.uk",
        confidence=0.9,
        method="test",
    )

    html = """
    <html>
      <body>
        <a href="/global/contact">Global contact</a>
        <a href="/global/global-partnerships">Global partnerships</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy.deep_probe(),
        homepage_html=html,
    )
    urls = [page.url for page in pages]

    assert "https://www.example.ac.uk/study/international/your-country" not in urls
    assert (
        "https://www.example.ac.uk/study/international-students/your-country/pakistan" not in urls
    )
    assert urls.index("https://www.example.ac.uk/about-us/contact-us") < urls.index(
        "https://www.example.ac.uk/international-admissions"
    )
    assert urls.index("https://www.example.ac.uk/international/contact-us") < urls.index(
        "https://www.example.ac.uk/international-admissions"
    )
    assert "https://www.example.ac.uk/study/study-abroad-and-exchanges/contact-us" not in urls
    assert "https://www.example.ac.uk/study-abroad/contact-us" not in urls
    assert "https://www.example.ac.uk/go-global/contact-us" not in urls
    assert "https://www.example.ac.uk/goglobal/contact-us" not in urls
    assert "https://www.example.ac.uk/global/contact-us" not in urls
    assert "https://www.example.ac.uk/international/agents" not in urls
    assert urls.index("https://www.example.ac.uk/global/contact") < urls.index(
        "https://www.example.ac.uk/international-admissions"
    )
    assert urls.index("https://www.example.ac.uk/global/global-partnerships") < urls.index(
        "https://www.example.ac.uk/international-admissions"
    )


def test_deep_probe_keeps_real_links_for_generic_contact_guesses() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="GB",
        homepage_url="https://www.example.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.example.ac.uk",
        resolved_url="https://www.example.ac.uk",
        confidence=0.9,
        method="test",
    )
    html = """
    <html>
      <body>
        <a href="/global/contact-us">Global contact us</a>
        <a href="/go-global/contact-us">Go Global contact</a>
        <a href="/study/study-abroad-and-exchanges/contact-us">Study abroad contact</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy.deep_probe(),
        homepage_html=html,
    )
    by_url = {page.url: page for page in pages}

    assert by_url["https://www.example.ac.uk/global/contact-us"].source == "homepage_link"
    assert by_url["https://www.example.ac.uk/go-global/contact-us"].source == "homepage_link"
    assert (
        by_url["https://www.example.ac.uk/study/study-abroad-and-exchanges/contact-us"].source
        == "homepage_link"
    )


def test_discover_candidate_pages_adds_leeds_business_partnership_paths() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Leeds",
        country_code="GB",
        homepage_url="https://www.leeds.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.leeds.ac.uk",
        resolved_url="https://www.leeds.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=80))
    urls = {page.url for page in pages}

    assert "https://www.leeds.ac.uk/business-partnerships/doc/commercialisation" in urls
    assert (
        "https://www.leeds.ac.uk/business-partnerships-access-expertise/doc/access-innovate-uk-funding"
        in urls
    )
    assert (
        "https://www.leeds.ac.uk/business-partnerships-access-expertise/doc/knowledge-transfer-partnerships"
        in urls
    )
    assert "https://www.leeds.ac.uk/business-partnerships/doc/recruit-students" in urls
    assert "https://www.leeds.ac.uk/philanthropic-partnerships" in urls


def test_deep_probe_discovery_filters_low_value_business_partnership_paths() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Leeds",
        country_code="GB",
        homepage_url="https://www.leeds.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.leeds.ac.uk",
        resolved_url="https://www.leeds.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy.deep_probe())
    urls = {page.url for page in pages}

    assert (
        "https://www.leeds.ac.uk/business-partnerships-access-expertise/doc/knowledge-transfer-partnerships"
        not in urls
    )
    assert "https://www.leeds.ac.uk/business-partnerships/doc/recruit-students" not in urls


def test_discover_candidate_pages_adds_heriot_watt_partnership_paths() -> None:
    institution = Institution(
        id="inst-1",
        name="Heriot-Watt University",
        country_code="GB",
        homepage_url="https://www.hw.ac.uk",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://www.hw.ac.uk",
        resolved_url="https://www.hw.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=80))
    urls = {page.url for page in pages}

    assert (
        "https://www.hw.ac.uk/about/our-schools/energy-geoscience-infrastructure-and-society/"
        "working-with-industry/knowledge-transfer-partnerships"
    ) in urls
    assert (
        "https://www.hw.ac.uk/about/professional-services/governance-and-legal-services/"
        "policy-and-governance/secretariat/university-executive/university-executive-committees/"
        "programme-management-board/partnerships-management-and-approval-group"
    ) in urls
    assert (
        "https://www.hw.ac.uk/about/professional-services/registry-services/"
        "academic-registry/academic-quality/academic-partnerships-and-accreditation/accreditation"
    ) in urls
    assert (
        "https://www.hw.ac.uk/about/our-schools/engineering-and-physical-sciences/"
        "research/research-centres-and-strategic-partnerships/optical-molecular-sensing-and-imaging-irc"
    ) in urls


def test_rank_candidate_pages_preserves_heuristic_paths_when_sitemap_is_large() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    sitemap_urls = [f"https://example.ac.uk/global/partnerships/{index}" for index in range(80)]

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=40),
        sitemap_urls=sitemap_urls,
    )
    urls = {page.url for page in pages}

    assert "https://example.ac.uk/international/contact-us" in urls
    assert (
        "https://example.ac.uk/about/values-vision-strategy/mental-health-and-wellbeing/student-mental-health-partnerships-project"
        in urls
    )


def test_discover_candidate_pages_adds_italy_locale_paths_for_italian_institutions() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="IT",
        homepage_url="https://example.it",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.it",
        resolved_url="https://example.it",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=80))
    urls = {page.url for page in pages}

    assert "https://example.it/ateneo/rapporti-internazionali" in urls
    assert "https://example.it/en/pagina-strutturale/staff" in urls


def test_discover_candidate_pages_adds_korea_locale_paths_for_korean_institutions() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="KR",
        homepage_url="https://example.ac.kr",
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.kr",
        resolved_url="https://example.ac.kr",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=80))
    urls = {page.url for page in pages}

    assert "https://example.ac.kr/oia" in urls
    assert "https://example.ac.kr/eng/international" in urls
    assert "https://example.ac.kr/global/admission" in urls


def test_discover_candidate_pages_adds_sitemap_urls() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50),
        sitemap_urls=["https://example.ac.uk/about/international-partnerships"],
    )
    page = next(
        page
        for page in pages
        if page.url == "https://example.ac.uk/about/international-partnerships"
    )

    assert page.source == "sitemap"
    assert page.reason == "sitemap URL matched discovery terms"


def test_discover_candidate_pages_adds_cms_urls() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50),
        cms_urls=["https://example.ac.uk/it/contatti/relazioni-internazionali"],
    )
    page = next(
        page
        for page in pages
        if page.url == "https://example.ac.uk/it/contatti/relazioni-internazionali"
    )

    assert page.source == "cms"
    assert page.reason == "CMS API URL matched discovery terms"


def test_rank_candidate_pages_avoids_failed_urls_by_default() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    failed = "https://example.ac.uk/international"

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50, retry_dead_pages=False),
        previous_trace={"failed_urls": [failed]},
    )

    assert failed not in {page.url for page in pages}


def test_rank_candidate_pages_penalizes_failed_urls_when_retry_allowed() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    failed = "https://example.ac.uk/international"

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50, retry_dead_pages=True),
        previous_trace={"failed_urls": [failed]},
    )
    failed_page = next(page for page in pages if page.url == failed)

    assert failed_page.already_seen
    assert failed_page.score < score_candidate_url(failed)


def test_rank_candidate_pages_caps_by_policy() -> None:
    pages = discover_candidate_pages(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        HomepageResolution(
            institution_id="inst-1",
            input_url="https://example.ac.uk",
            resolved_url="https://example.ac.uk",
            confidence=0.9,
            method="test",
        ),
        AgentPolicy(max_pages=3),
    )

    assert len(pages) == 3


def test_rank_candidate_pages_keeps_homepage_when_capping() -> None:
    pages = discover_candidate_pages(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        HomepageResolution(
            institution_id="inst-1",
            input_url="https://example.ac.uk",
            resolved_url="https://example.ac.uk",
            confidence=0.9,
            method="test",
        ),
        AgentPolicy(max_pages=3),
    )

    assert len(pages) == 3
    assert "https://example.ac.uk" in {page.url for page in pages}
