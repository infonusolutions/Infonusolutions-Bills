from .models import CompanyProfile


def company(request):
    """Expose the company profile to every template (navbar, footer, PWA)."""
    return {"company": CompanyProfile.load()}
