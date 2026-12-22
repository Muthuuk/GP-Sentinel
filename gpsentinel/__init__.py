"""GP-Sentinel: an AI agent helper for NHS GP surgeries (research demonstrator on invented data).

Modules in this version:
  M1  practice registers (synthetic practice list, flu-eligible and vulnerable-patient registers)
  M2  flu vaccine tracker (eligibility, invites and reminders on a simulated practice clock, uptake)
  M8  health results (3D body, trend graphs, practice-wide 3D towers) with fixed, visible rules
  M7  local and national health trends from published open data, with fixed rules for every label
  M3  two-way check-ins: the patient answers, fixed safety rules sort the answer, the surgery acts
  M9  patient sovereignty: choices signed by the patient on a demonstration blockchain
  M10 the app judged by the author's trust model V-EGRCSPbyD, with live attacks
The VirtualMDT-Rx team (M4) runs inside the app. Later versions add reports (M5).
"""
__version__ = "0.6.0"
