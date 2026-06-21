"""Communications compliance + campaign management (Phase 2F).

Makes outbound communications legally deliverable in India and manageable at scale:
- DLT/TRAI registration is a HARD GATE for SMS (an unregistered template silently fails to
  deliver, so it is blocked at send — never a warning),
- WhatsApp template approval lifecycle (Meta) gates the BSP send path,
- templates are first-class here (versioned, multilingual, approval workflow) and the 2C
  connectors consume only approved + registered templates,
- campaigns over segments with scheduling, throttling, and stable A/B testing.

Consent (2B) is checked per recipient at send; every send is audited (2B); A/B outcomes feed the
2A analytics and become Phase-3 next-best-action training signal.
"""
