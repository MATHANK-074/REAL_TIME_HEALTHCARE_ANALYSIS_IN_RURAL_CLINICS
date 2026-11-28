import React, { useState, useRef, useEffect } from 'react';
import {
  HelpCircle,
  X,
  ChevronRight,
  ChevronLeft,
  CheckCircle2,
  Stethoscope,
  Brain,
  UserCheck,
  ShieldCheck,
  Activity,
  GitBranch,
  LogIn,
  Compass
} from 'lucide-react';
import './WorkflowGuide.css';

const TOUR_STEPS = [
  {
    badge: 'Overview',
    badgeBg: '#e0f2fe',
    badgeColor: '#0369a1',
    title: 'Welcome to RuralCare AI',
    desc: 'An AI-powered clinical decision support & rural healthcare platform built for Erode District (10 Taluks & 465 Villages). Use this 1-minute tour to test every user role with one-click demo logins.',
    checklist: [
      'Step 1: Nurse logs patient vitals (with validation & offline sync).',
      'Step 2: 3 ML models screen Diabetes, Hypertension & Maternal risks in real time.',
      'Step 3: Taluk Doctor reviews the AI prediction and completes clinical assessment.',
      'Step 4: Patient logs into the Patient Portal to view records, predictions & alerts.'
    ],
    credentials: null
  },
  {
    badge: 'Role 1 • Nurse',
    badgeBg: '#dcfce7',
    badgeColor: '#15803d',
    title: 'Field Nurse — Vitals & AI Screening',
    desc: 'Start here! Nurses capture patient vitals at the village clinic. Validated vitals automatically run through 3 ML models and route high-risk cases to the Taluk Doctor.',
    checklist: [
      'Open Nurse Dashboard and select a patient (e.g., Kumar or Ravi).',
      'Click "Log Vitals" and enter BP, Glucose, BMI, Heart Rate, etc.',
      'Submit to see real-time AI risk screening and Doctor queue routing.'
    ],
    credentials: {
      roleLabel: 'Nurse (Perundurai East)',
      email: 'perundurai-east.nurse@ruralcare.com',
      password: 'password123'
    }
  },
  {
    badge: 'Role 2 • Doctor',
    badgeBg: '#fef3c7',
    badgeColor: '#b45309',
    title: 'Taluk Doctor — Clinical Review Queue',
    desc: 'Doctors receive routed patient assessments for their Taluk, inspect ML risk factors (explainability), and submit final clinical decisions.',
    checklist: [
      'Open Doctor Dashboard to view Pending Clinical Reviews.',
      'Inspect the AI risk level and top contributing health factors.',
      'Complete the assessment — the patient is notified automatically.'
    ],
    credentials: {
      roleLabel: 'Doctor (Perundurai Taluk)',
      email: 'perundurai.doctor@ruralcare.com',
      password: 'password123'
    }
  },
  {
    badge: 'Role 3 • Patient',
    badgeBg: '#ede9fe',
    badgeColor: '#6d28d9',
    title: 'Patient Portal — Health & Notifications',
    desc: 'Patients have their own dedicated portal to track vitals history, AI risk reports, scheduled follow-ups, and doctor review notifications.',
    checklist: [
      'View Health Summary, Vitals History, and AI Risk Predictions.',
      'Check Follow-ups and Notifications from your Taluk Doctor.',
      'View your assigned Doctor, Nurse, and Village details in Profile.'
    ],
    credentials: {
      roleLabel: 'Patient (Kumar • RH-0001)',
      email: 'rh-0001@ruralcare.com',
      password: '9876543210'
    }
  },
  {
    badge: 'Role 4 • Admin',
    badgeBg: '#fee2e2',
    badgeColor: '#b91c1c',
    title: 'District Admin — Territory & Staff Control',
    desc: 'District Admins oversee Erode District coverage, register doctors and nurses, and manage taluk/village assignments.',
    checklist: [
      'Explore Erode District -> Taluks -> Villages territory hierarchy.',
      'Register new staff or update Doctor/Nurse location scopes.',
      'Monitor district-wide clinical activity and coverage.'
    ],
    credentials: {
      roleLabel: 'District Admin (Erode)',
      email: 'erode.admin@ruralcare.com',
      password: 'password123'
    }
  }
];

const FULL_WORKFLOW_NODES = [
  {
    icon: Activity,
    bg: '#dcfce7',
    color: '#15803d',
    title: '1. Village Clinic Data Capture (Nurse)',
    desc: 'Nurses register patients and log vitals (BP, Blood Glucose, Weight, Height, Heart Rate, Temperature) with strict clinical range validation and IndexedDB offline sync.',
    tag: 'React PWA • Form Validation • Offline Queue'
  },
  {
    icon: Brain,
    bg: '#e0f2fe',
    color: '#0284c7',
    title: '2. Real-Time ML Risk Screening (3 Models)',
    desc: 'FastAPI preprocesses vitals and runs Diabetes, Hypertension/Cardiovascular, and Maternal Health ML models, generating risk probabilities and top feature explanations.',
    tag: 'FastAPI • scikit-learn • Feature Explainability'
  },
  {
    icon: Stethoscope,
    bg: '#fef3c7',
    color: '#b45309',
    title: '3. Taluk-Based Doctor Review Queue',
    desc: 'Records are routed using the District -> Taluk -> Village hierarchy to the assigned Taluk Doctor, who reviews AI insights, adds clinical notes, and marks assessments complete.',
    tag: 'MongoDB • Role-Based Routing • Clinical Queue'
  },
  {
    icon: UserCheck,
    bg: '#ede9fe',
    color: '#6d28d9',
    title: '4. Patient Portal & Automated Alerts',
    desc: 'Once the Doctor completes a review, the patient receives an in-app notification and can inspect their vitals history, AI risk reports, and follow-up schedule.',
    tag: 'Patient Portal • 7 Views • Real-Time Notifications'
  },
  {
    icon: ShieldCheck,
    bg: '#f1f5f9',
    color: '#334155',
    title: '5. District Governance & Analytics (Admin)',
    desc: 'District Admins manage staff accounts, assign Taluk/Village jurisdictions across Erode District, and monitor clinic coverage.',
    tag: 'JWT Auth • RBAC • Territory Hierarchy'
  }
];

const WorkflowGuide = ({ onFillCredentials }) => {
  const [open, setOpen] = useState(false);
  const [activeTab, setActiveTab] = useState('tour'); // 'tour' | 'workflow'
  const [stepIndex, setStepIndex] = useState(0);

  // Draggable position (top-left coordinates of the circular button)
  const BUTTON_SIZE = 58;
  const MARGIN = 24;
  const [pos, setPos] = useState(() => ({
    x: Math.max(MARGIN, (typeof window !== 'undefined' ? window.innerWidth : 1200) - BUTTON_SIZE - 28),
    y: Math.max(MARGIN, (typeof window !== 'undefined' ? window.innerHeight : 800) - BUTTON_SIZE - 28)
  }));
  const [isDragging, setIsDragging] = useState(false);
  const dragRef = useRef({ active: false, moved: false, startX: 0, startY: 0, origX: 0, origY: 0 });

  useEffect(() => {
    const handleResize = () => {
      setPos((prev) => ({
        x: Math.min(Math.max(8, prev.x), window.innerWidth - BUTTON_SIZE - 8),
        y: Math.min(Math.max(8, prev.y), window.innerHeight - BUTTON_SIZE - 8)
      }));
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  const handlePointerDown = (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      active: true,
      moved: false,
      startX: e.clientX,
      startY: e.clientY,
      origX: pos.x,
      origY: pos.y
    };
    setIsDragging(true);
  };

  const handlePointerMove = (e) => {
    if (!dragRef.current.active) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
      dragRef.current.moved = true;
    }
    const nextX = Math.min(Math.max(8, dragRef.current.origX + dx), window.innerWidth - BUTTON_SIZE - 8);
    const nextY = Math.min(Math.max(8, dragRef.current.origY + dy), window.innerHeight - BUTTON_SIZE - 8);
    setPos({ x: nextX, y: nextY });
  };

  const handlePointerUp = () => {
    if (!dragRef.current.active) return;
    const wasMoved = dragRef.current.moved;
    dragRef.current.active = false;
    setIsDragging(false);
    if (!wasMoved) {
      setOpen(true);
    }
  };

  const currentStep = TOUR_STEPS[stepIndex];
  const labelOnRight = typeof window !== 'undefined' && pos.x < window.innerWidth / 2;

  const handleAutoFill = (creds) => {
    if (onFillCredentials && creds) {
      onFillCredentials(creds.email, creds.password);
      setOpen(false);
    }
  };

  return (
    <>
      {/* Draggable Floating Circular Button */}
      <div
        className={`wg-fab-wrapper ${isDragging ? 'dragging' : ''}`}
        style={{
          left: `${pos.x}px`,
          top: `${pos.y}px`
        }}
      >
        {!isDragging && (
          <span className={`wg-fab-label ${labelOnRight ? 'right' : 'left'}`}>
            Demo Tour &amp; Workflow
          </span>
        )}
        <button
          type="button"
          className="wg-fab"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          aria-label="Open Demo Tour and Project Workflow (drag to move)"
          title="Click for Demo Tour & Workflow • Drag to move anywhere"
        >
          <span className="wg-fab-pulse" />
          <HelpCircle size={26} />
        </button>
      </div>

      {/* Modal */}
      {open && (
        <div className="wg-backdrop" onClick={() => setOpen(false)}>
          <div className="wg-modal" onClick={(e) => e.stopPropagation()}>
            <div className="wg-header">
              <div className="wg-header-title">
                <Compass size={20} color="#0284c7" />
                <h3>RuralCare AI — Guide</h3>
                <span>Recruiter Demo</span>
              </div>
              <button
                type="button"
                className="wg-close-btn"
                onClick={() => setOpen(false)}
                aria-label="Close guide"
              >
                <X size={18} />
              </button>
            </div>

            <div className="wg-tabs">
              <button
                type="button"
                className={`wg-tab ${activeTab === 'tour' ? 'active' : ''}`}
                onClick={() => setActiveTab('tour')}
              >
                <LogIn size={15} />
                Step-by-Step Login Tour
              </button>
              <button
                type="button"
                className={`wg-tab ${activeTab === 'workflow' ? 'active' : ''}`}
                onClick={() => setActiveTab('workflow')}
              >
                <GitBranch size={15} />
                Full Project Workflow
              </button>
            </div>

            <div className="wg-body">
              {activeTab === 'tour' ? (
                <>
                  <div className="wg-step-progress">
                    <span className="wg-step-counter">
                      Step {stepIndex + 1} of {TOUR_STEPS.length}
                    </span>
                    <div className="wg-dots">
                      {TOUR_STEPS.map((_, idx) => (
                        <button
                          key={idx}
                          type="button"
                          className={`wg-dot ${idx === stepIndex ? 'active' : ''}`}
                          onClick={() => setStepIndex(idx)}
                          aria-label={`Go to step ${idx + 1}`}
                        />
                      ))}
                    </div>
                  </div>

                  <div className="wg-step-card">
                    <span
                      className="wg-step-badge"
                      style={{
                        backgroundColor: currentStep.badgeBg,
                        color: currentStep.badgeColor
                      }}
                    >
                      {currentStep.badge}
                    </span>
                    <h4 className="wg-step-title">{currentStep.title}</h4>
                    <p className="wg-step-desc">{currentStep.desc}</p>

                    <ul className="wg-checklist">
                      {currentStep.checklist.map((item, idx) => (
                        <li key={idx}>
                          <CheckCircle2
                            size={16}
                            color="#0284c7"
                            style={{ flexShrink: 0, marginTop: '2px' }}
                          />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>

                    {currentStep.credentials && (
                      <div className="wg-cred-box">
                        <div className="wg-cred-details">
                          <div>
                            <strong>{currentStep.credentials.roleLabel}</strong>
                          </div>
                          <div>
                            Email: <code>{currentStep.credentials.email}</code>
                          </div>
                          <div>
                            Password: <code>{currentStep.credentials.password}</code>
                          </div>
                        </div>
                        <button
                          type="button"
                          className="wg-autofill-btn"
                          onClick={() => handleAutoFill(currentStep.credentials)}
                        >
                          <LogIn size={15} />
                          Auto-Fill Login
                        </button>
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="wg-workflow-list">
                  {FULL_WORKFLOW_NODES.map((node, idx) => {
                    const Icon = node.icon;
                    return (
                      <div key={idx} className="wg-wf-node">
                        <div
                          className="wg-wf-icon"
                          style={{ backgroundColor: node.bg, color: node.color }}
                        >
                          <Icon size={20} />
                        </div>
                        <div className="wg-wf-content">
                          <h4>{node.title}</h4>
                          <p>{node.desc}</p>
                          <span className="wg-wf-tag">{node.tag}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="wg-footer">
              {activeTab === 'tour' ? (
                <>
                  <button
                    type="button"
                    className="wg-nav-btn"
                    onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
                    disabled={stepIndex === 0}
                  >
                    <ChevronLeft size={16} />
                    Back
                  </button>
                  {stepIndex < TOUR_STEPS.length - 1 ? (
                    <button
                      type="button"
                      className="wg-nav-btn primary"
                      onClick={() => setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1))}
                    >
                      Next Step
                      <ChevronRight size={16} />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="wg-nav-btn primary"
                      onClick={() => setActiveTab('workflow')}
                    >
                      View Full Workflow
                      <ChevronRight size={16} />
                    </button>
                  )}
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="wg-nav-btn"
                    onClick={() => setActiveTab('tour')}
                  >
                    <ChevronLeft size={16} />
                    Back to Login Tour
                  </button>
                  <button
                    type="button"
                    className="wg-nav-btn primary"
                    onClick={() => setOpen(false)}
                  >
                    Got It, Let&apos;s Test!
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
};

export default WorkflowGuide;
