import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../services/api';
import { 
  queueOfflinePatient, 
  queueOfflineVitals, 
  queueOfflineFollowupUpdate
} from '../services/offlineSyncManager';
import * as offlineStorage from '../services/offlineStorage';
import { 
  Search, 
  UserPlus, 
  Heart, 
  Activity, 
  CheckCircle,
  User,
  Navigation,
  Calendar,
  FileText,
  MapPin,
  Clock,
  AlertTriangle,
  CheckCircle2,
  Eye,
  X,
  RefreshCw,
  Bell,
  WifiOff
} from 'lucide-react';
import FieldVisitModal from '../components/FieldVisitModal';
import SyncStatusBadge from '../components/SyncStatusBadge';

// Valid clinical bounds for Nurse entry forms
const VITAL_LIMITS = {
  weight: { min: 1, max: 200, label: 'Weight (kg)' },
  height: { min: 40, max: 250, label: 'Height (cm)' },
  systolic: { min: 50, max: 250, label: 'Systolic BP (mmHg)' },
  diastolic: { min: 30, max: 150, label: 'Diastolic BP (mmHg)' },
  heartRate: { min: 30, max: 180, label: 'Heart Rate (bpm)' },
  temp: { min: 90, max: 108, label: 'Temperature (°F)' },
  glucose: { min: 20, max: 600, label: 'Blood Glucose (mg/dL)' },
  cholesterol: { min: 50, max: 500, label: 'Cholesterol (mg/dL)' },
  insulin: { min: 0, max: 1000, label: 'Insulin Level' },
  pregnancies: { min: 0, max: 20, label: 'Number of Pregnancies' }
};

// Helper for vital ranges
const getVitalStatus = (name, value) => {
  if (value === '' || value === null || value === undefined) return null;
  const val = parseFloat(value);
  if (isNaN(val)) return { status: 'danger', msg: 'Invalid number' };

  const bounds = VITAL_LIMITS[name];
  if (bounds && (val < bounds.min || val > bounds.max)) {
    return { status: 'danger', msg: `Invalid (${bounds.min}–${bounds.max})` };
  }

  switch (name) {
    case 'systolic':
      if (val > 180) return { status: 'danger', msg: 'Critical High!' };
      if (val > 140) return { status: 'warning', msg: 'High' };
      if (val < 90) return { status: 'warning', msg: 'Low' };
      return { status: 'success', msg: 'Normal' };
    case 'diastolic':
      if (val > 120) return { status: 'danger', msg: 'Critical High!' };
      if (val > 90) return { status: 'warning', msg: 'High' };
      if (val < 60) return { status: 'warning', msg: 'Low' };
      return { status: 'success', msg: 'Normal' };
    case 'heartRate':
      if (val > 120 || val < 50) return { status: 'danger', msg: 'Abnormal' };
      if (val > 100 || val < 60) return { status: 'warning', msg: 'Slightly Abnormal' };
      return { status: 'success', msg: 'Normal' };
    case 'glucose':
      if (val > 250 || val < 50) return { status: 'danger', msg: 'Critical!' };
      if (val > 140 || val < 70) return { status: 'warning', msg: 'Out of Range' };
      return { status: 'success', msg: 'Normal' };
    case 'temp':
      if (val > 103 || val < 95) return { status: 'danger', msg: 'Critical!' };
      if (val > 100.4 || val < 97) return { status: 'warning', msg: 'Out of Range' };
      return { status: 'success', msg: 'Normal' };
    default:
      return bounds ? { status: 'success', msg: 'Valid' } : null;
  }
};

const renderVitalInput = (label, name, value, setter, type="number", step="1", required=false, placeholder="") => {
  const statusInfo = getVitalStatus(name, value);
  const bounds = VITAL_LIMITS[name];
  const borderColor = statusInfo 
    ? statusInfo.status === 'danger' ? '#ef4444' 
      : statusInfo.status === 'warning' ? '#f59e0b' 
      : '#10b981'
    : 'var(--border-color)';
    
  return (
    <div className="form-group">
      <label className="form-label">
        {label}
        {statusInfo && (
          <span style={{ 
            marginLeft: '8px', 
            fontSize: '0.75rem', 
            color: borderColor,
            fontWeight: 'bold'
          }}>
            • {statusInfo.msg}
          </span>
        )}
      </label>
      <input 
        type={type} 
        step={step} 
        min={bounds?.min}
        max={bounds?.max}
        className="form-control" 
        value={value} 
        onChange={(e) => setter(e.target.value)} 
        required={required}
        placeholder={placeholder || (bounds ? `${bounds.min}–${bounds.max}` : '')}
        style={{ borderColor: borderColor, transition: 'border-color 0.3s ease', borderWidth: statusInfo ? '2px' : '1px' }}
      />
    </div>
  );
};

const NurseDashboard = ({ user }) => {
  const navigate = useNavigate();
  const [patients, setPatients] = useState([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  
  // Modals visibility state
  const [showRegModal, setShowRegModal] = useState(false);
  const [showVitalsModal, setShowVitalsModal] = useState(false);
  const [showFieldVisitModal, setShowFieldVisitModal] = useState(false);
  const [selectedPatient, setSelectedPatient] = useState(null);
  const [registeredPatient, setRegisteredPatient] = useState(null);
  
  // Field Visit State
  const [fieldVisits, setFieldVisits] = useState([]);

  // Followups State & Filters
  const [followups, setFollowups] = useState([]);
  const [followupsLoading, setFollowupsLoading] = useState(false);
  const [followupSearch, setFollowupSearch] = useState('');
  const [followupStatus, setFollowupStatus] = useState('ALL');
  const [followupStartDate, setFollowupStartDate] = useState('');
  const [followupEndDate, setFollowupEndDate] = useState('');
  const [selectedFollowupDetail, setSelectedFollowupDetail] = useState(null);

  // Vitals Entry Reminders State & Filters
  const [reminders, setReminders] = useState([]);
  const [remindersLoading, setRemindersLoading] = useState(false);
  const [reminderSearch, setReminderSearch] = useState('');
  const [reminderStatusFilter, setReminderStatusFilter] = useState('ALL');

  // New Patient Form State
  const [regName, setRegName] = useState('');
  const [regAge, setRegAge] = useState('');
  const [regGender, setRegGender] = useState('Male');
  const [regPhone, setRegPhone] = useState('');
  const [regAddress, setRegAddress] = useState('');
  const [regBlood, setRegBlood] = useState('O+');
  const [regEmergency, setRegEmergency] = useState('');
  const [regDisease, setRegDisease] = useState('None');
  const [regAllergies, setRegAllergies] = useState('None');
  const [regVillageId, setRegVillageId] = useState('');
  const [villages, setVillages] = useState([]);
  const [isRegistering, setIsRegistering] = useState(false);

  // Vitals Form State
  const [vWeight, setVWeight] = useState('');
  const [vHeight, setVHeight] = useState('');
  const [vSystolic, setVSystolic] = useState('');
  const [vDiastolic, setVDiastolic] = useState('');
  const [vHeartRate, setVHeartRate] = useState('');
  const [vTemp, setVTemp] = useState('');
  const [vGlucose, setVGlucose] = useState('');
  const [vCholesterol, setVCholesterol] = useState('');
  const [vInsulin, setVInsulin] = useState('');
  const [vPregnancies, setVPregnancies] = useState('0');
  const [vSmoking, setVSmoking] = useState('NEVER');
  const [vSymptoms, setVSymptoms] = useState('');
  const [vNotes, setVNotes] = useState('');
  const [savingVitals, setSavingVitals] = useState(false);
  const [vitalsError, setVitalsError] = useState('');

  const [profile, setProfile] = useState(user || null);
  const [pendingPatientIds, setPendingPatientIds] = useState(new Set());

  // Helper to extract active user id
  const getUid = useCallback(() => {
    return user?.id || user?._id || profile?.id || profile?._id || null;
  }, [user, profile]);

  const updatePendingPatientIds = useCallback(async () => {
    const uid = getUid();
    if (!uid) return;
    try {
      const queue = await offlineStorage.getQueue(uid);
      const pids = new Set();
      (queue || []).forEach(action => {
        if (action.tempId) pids.add(String(action.tempId));
        if (action.payload && action.payload.patient_id) pids.add(String(action.payload.patient_id));
      });
      setPendingPatientIds(pids);
    } catch (e) {
      console.warn('Error reading queue for pending patient IDs:', e);
    }
  }, [getUid]);

  // Load patients list with offline caching and offline patient inclusion
  const loadPatients = useCallback(async () => {
    const uid = getUid();
    try {
      let data = [];
      try {
        data = await api.getPatients(searchQuery);
        if (uid && Array.isArray(data)) {
          await offlineStorage.setCachedPatients(uid, data);
        }
      } catch (netErr) {
        // Fallback to local IndexedDB cache when network is unavailable
        if (uid) {
          const cached = await offlineStorage.getCachedPatients(uid);
          if (cached && cached.length > 0) {
            data = cached;
            if (searchQuery.trim()) {
              const q = searchQuery.toLowerCase();
              data = data.filter(p => 
                (p.name || '').toLowerCase().includes(q) ||
                (p.patient_code || '').toLowerCase().includes(q) ||
                (p.phone || '').includes(q)
              );
            }
          } else {
            throw netErr;
          }
        } else {
          throw netErr;
        }
      }

      // Merge any pending offline-registered patients from IndexedDB
      if (uid) {
        try {
          const localCached = await offlineStorage.getCachedPatients(uid);
          const pendingOffline = localCached.filter(p => p._isOffline || String(p.id).startsWith('temp_pat_'));
          
          // Deduplicate by ID
          const existingIds = new Set(data.map(p => String(p.id || p._id)));
          const toAdd = pendingOffline.filter(p => !existingIds.has(String(p.id || p._id)));
          data = [...toAdd, ...data];
        } catch (mergeErr) {
          console.warn('Could not merge offline-pending patients:', mergeErr);
        }
      }

      setPatients(data);
      await updatePendingPatientIds();
    } catch (e) {
      setError('Failed to fetch patients: ' + (e.message || e));
      console.error('Failed to fetch patients', e);
    }
  }, [searchQuery, getUid, updatePendingPatientIds]);

  const loadUserProfile = useCallback(async () => {
    try {
      const me = await api.getMe();
      if (me) {
        setProfile(me);
        if (me.village_id) {
          setRegVillageId(me.village_id);
        }
      }
    } catch (e) {
      console.error('Failed to fetch user profile', e);
    }
  }, []);

  const loadVillages = useCallback(async () => {
    const uid = getUid();
    try {
      const data = await api.getVillages();
      setVillages(data);
      if (uid && Array.isArray(data)) {
        await offlineStorage.setCachedVillages(uid, data);
      }
    } catch (e) {
      console.warn('Failed to fetch villages from network, checking cache...', e);
      if (uid) {
        try {
          const cached = await offlineStorage.getCachedVillages(uid);
          if (cached && cached.length > 0) {
            setVillages(cached);
          }
        } catch (cErr) {
          console.error('Failed reading cached villages:', cErr);
        }
      }
    }
  }, [getUid]);

  const loadFieldVisits = useCallback(async () => {
    try {
      const data = await api.getFieldVisits();
      setFieldVisits(data);
    } catch (e) {
      console.error('Failed to fetch field visits', e);
    }
  }, []);

  const loadFollowups = useCallback(async () => {
    const uid = getUid();
    try {
      setFollowupsLoading(true);
      const data = await api.getFollowups();
      setFollowups(Array.isArray(data) ? data : []);
      if (uid && Array.isArray(data)) {
        await offlineStorage.setCachedFollowups(uid, data);
      }
    } catch (e) {
      console.warn('Failed to fetch followups from network, checking cache...', e);
      if (uid) {
        try {
          const cached = await offlineStorage.getCachedFollowups(uid);
          if (cached && cached.length > 0) {
            setFollowups(cached);
          }
        } catch (cErr) {
          console.error('Failed reading cached followups:', cErr);
        }
      }
    } finally {
      setFollowupsLoading(false);
    }
  }, [getUid]);

  const loadVitalsReminders = useCallback(async () => {
    try {
      setRemindersLoading(true);
      const data = await api.getVitalsReminders();
      setReminders(Array.isArray(data) ? data : []);
    } catch (e) {
      console.error('Failed to fetch vitals reminders', e);
    } finally {
      setRemindersLoading(false);
    }
  }, []);


  // Helper to reset vitals form
  const resetVitals = () => {
    setVWeight('');
    setVHeight('');
    setVSystolic('');
    setVDiastolic('');
    setVHeartRate('');
    setVTemp('');
    setVGlucose('');
    setVCholesterol('');
    setVInsulin('');
    setVPregnancies('0');
    setVSmoking('NEVER');
    setVSymptoms('');
    setVNotes('');
  };

  // Helper function to determine live follow-up status & overdue days
  const getFollowupComputedStatus = (f) => {
    const rawStatus = (f.status || 'PENDING').toUpperCase();
    if (rawStatus === 'COMPLETED') {
      return { key: 'COMPLETED', label: 'Completed', badgeClass: 'badge-completed', overdueDays: 0 };
    }
    if (rawStatus === 'CANCELLED') {
      return { key: 'CANCELLED', label: 'Cancelled', badgeClass: 'badge-cancelled', overdueDays: 0 };
    }

    const priorityUpper = (f.priority || '').toUpperCase();
    const isDoctorCritical = priorityUpper === 'CRITICAL' || priorityUpper === 'URGENT';

    const today = new Date();
    today.setHours(0, 0, 0, 0);

    const fDate = new Date(f.followup_date);
    fDate.setHours(0, 0, 0, 0);

    const diffTime = today.getTime() - fDate.getTime();
    const diffDays = Math.round(diffTime / (1000 * 60 * 60 * 24));

    if (isDoctorCritical) {
      return {
        key: 'CRITICAL',
        label: 'CRITICAL — CONTACT DOCTOR IMMEDIATELY',
        badgeClass: 'badge-critical',
        overdueDays: diffDays > 0 ? diffDays : 0,
        isCritical: true
      };
    } else if (diffDays > 0) {
      return { 
        key: 'OVERDUE', 
        label: `Overdue by ${diffDays}d`, 
        badgeClass: 'badge-overdue', 
        overdueDays: diffDays,
        isCritical: false
      };
    } else if (diffDays === 0) {
      return { key: 'DUE_TODAY', label: 'Due Today', badgeClass: 'badge-due-today', overdueDays: 0, isCritical: false };
    } else {
      return { key: 'UPCOMING', label: 'Upcoming', badgeClass: 'badge-upcoming', overdueDays: 0, isCritical: false };
    }
  };

  // Follow-up Summary Counts from actual backend data for this nurse's authorized village
  const followupSummary = followups.reduce((acc, f) => {
    const comp = getFollowupComputedStatus(f);
    acc.total += 1;
    if (comp.key === 'COMPLETED') acc.completed += 1;
    else if (comp.key === 'DUE_TODAY' || (comp.isCritical && comp.overdueDays === 0)) acc.dueToday += 1;
    else if (comp.key === 'OVERDUE' || (comp.isCritical && comp.overdueDays > 0)) acc.overdue += 1;
    else if (comp.key === 'UPCOMING') acc.upcoming += 1;
    return acc;
  }, { total: 0, dueToday: 0, overdue: 0, completed: 0, upcoming: 0 });

  // Filtered & Strictly Prioritized Active Followups:
  // Excludes COMPLETED and CANCELLED follow-ups from the nurse's active list
  const activeFollowups = followups.filter(f => {
    const s = (f.status || 'PENDING').toUpperCase();
    return s !== 'COMPLETED' && s !== 'CANCELLED';
  });

  const filteredFollowups = activeFollowups.filter(f => {
    if (followupSearch.trim()) {
      const q = followupSearch.trim().toLowerCase();
      const name = (f.patient_name || '').toLowerCase();
      const code = (f.patient_code || '').toLowerCase();
      const pid = String(f.patient_id || '').toLowerCase();
      if (!name.includes(q) && !code.includes(q) && !pid.includes(q)) return false;
    }

    if (followupStatus !== 'ALL') {
      const comp = getFollowupComputedStatus(f);
      if (followupStatus === 'CRITICAL' && !comp.isCritical) return false;
      if (followupStatus === 'OVERDUE' && comp.key !== 'OVERDUE' && !(comp.isCritical && comp.overdueDays > 0)) return false;
      if (followupStatus === 'DUE_TODAY' && comp.key !== 'DUE_TODAY') return false;
      if (followupStatus === 'UPCOMING' && comp.key !== 'UPCOMING') return false;
    }

    if (followupStartDate) {
      const fDateStr = new Date(f.followup_date).toISOString().split('T')[0];
      if (fDateStr < followupStartDate) return false;
    }
    if (followupEndDate) {
      const fDateStr = new Date(f.followup_date).toISOString().split('T')[0];
      if (fDateStr > followupEndDate) return false;
    }

    return true;
  }).sort((a, b) => {
    // Priority Ordering Rule:
    // A. Doctor-designated critical/urgent follow-ups requiring immediate action
    // B. Overdue pending follow-ups
    // C. Follow-ups due today
    // D. Upcoming follow-ups, earliest date first
    const compA = getFollowupComputedStatus(a);
    const compB = getFollowupComputedStatus(b);

    const getRank = (comp) => {
      if (comp.isCritical) return 1;
      if (comp.key === 'OVERDUE') return 2;
      if (comp.key === 'DUE_TODAY') return 3;
      return 4; // UPCOMING
    };

    const rankA = getRank(compA);
    const rankB = getRank(compB);

    if (rankA !== rankB) {
      return rankA - rankB;
    }

    // Within same priority bucket, sort by scheduled date ascending (earliest first)
    const timeA = new Date(a.followup_date).getTime();
    const timeB = new Date(b.followup_date).getTime();
    return timeA - timeB;
  });

  // Vitals Reminders Computed Filtering & Sorting
  const filteredReminders = reminders.filter((rem) => {
    // 1. Search filter
    if (reminderSearch.trim()) {
      const q = reminderSearch.toLowerCase();
      const nameMatch = (rem.patient_name || '').toLowerCase().includes(q);
      const codeMatch = (rem.patient_code || '').toLowerCase().includes(q);
      const reasonMatch = (rem.reminder_reason || '').toLowerCase().includes(q);
      if (!nameMatch && !codeMatch && !reasonMatch) return false;
    }

    // 2. Status filter
    if (reminderStatusFilter !== 'ALL') {
      if (rem.reminder_status !== reminderStatusFilter) return false;
    }

    return true;
  }).sort((a, b) => {
    // Priority order:
    // 1. Entry Needed (patient without required baseline vitals)
    // 2. Due for Review
    // 3. Recorded (routine up to date)
    const rankMap = { 'Entry Needed': 1, 'Due for Review': 2, 'Recorded': 3 };
    const rankA = rankMap[a.reminder_status] || 9;
    const rankB = rankMap[b.reminder_status] || 9;
    if (rankA !== rankB) return rankA - rankB;

    // Secondary: if both due for review with scheduled date, earliest first
    if (a.scheduled_date && b.scheduled_date) {
      return new Date(a.scheduled_date).getTime() - new Date(b.scheduled_date).getTime();
    }
    return 0;
  });

  const remindersSummary = {
    total: reminders.length,
    entryNeeded: reminders.filter(r => r.reminder_status === 'Entry Needed').length,
    dueReview: reminders.filter(r => r.reminder_status === 'Due for Review').length,
    recorded: reminders.filter(r => r.reminder_status === 'Recorded').length
  };

  // Initial load on mount
  useEffect(() => {
    loadUserProfile();
    loadVillages();
    loadFieldVisits();
    loadFollowups();
    loadVitalsReminders();
  }, [loadUserProfile, loadVillages, loadFieldVisits, loadFollowups, loadVitalsReminders]);


  // Load patients when search query changes
  useEffect(() => {
    loadPatients();
  }, [loadPatients]);

  const handleRegisterPatient = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    // Validate patient registration fields
    const trimmedName = regName.trim();
    if (trimmedName.length < 2 || !/[a-zA-Z\u0B80-\u0BFF]/.test(trimmedName)) {
      setError('Please enter a valid patient name (at least 2 letters).');
      return;
    }
    const parsedAge = parseInt(regAge, 10);
    if (isNaN(parsedAge) || parsedAge < 0 || parsedAge > 120 || String(regAge).trim() !== String(parsedAge)) {
      setError('Age must be a whole number between 0 and 120.');
      return;
    }
    const cleanPhone = regPhone ? regPhone.trim() : '';
    if (cleanPhone && !/^\d{10}$/.test(cleanPhone)) {
      setError('Mobile number must be exactly 10 digits.');
      return;
    }
    const cleanEmergency = regEmergency ? regEmergency.trim() : '';
    if (cleanEmergency && !/^\d{10}$/.test(cleanEmergency)) {
      setError('Emergency contact number must be exactly 10 digits.');
      return;
    }

    setIsRegistering(true);

    const activeVillage = regVillageId || profile?.village_id || user?.village_id;

    const patientPayload = {
      name: regName.trim(),
      age: parseInt(regAge),
      gender: regGender,
      phone: regPhone ? regPhone.trim() : null,
      address: regAddress ? regAddress.trim() : null,
      blood_group: regBlood || null,
      emergency_contact: regEmergency ? regEmergency.trim() : null,
      existing_disease: regDisease || null,
      allergies: regAllergies || null,
      village_id: activeVillage || null
    };

    const isOffline = typeof navigator !== 'undefined' && !navigator.onLine;

    if (isOffline) {
      try {
        const offlinePat = await queueOfflinePatient(patientPayload);
        setRegisteredPatient({
          ...offlinePat,
          email: `${offlinePat.patient_code.toLowerCase()}@ruralcare.com`,
          password: regPhone || 'password123',
          _isOffline: true
        });
        setSuccess('Patient saved on this device. Synchronization will occur when the server becomes available.');
        setShowRegModal(false);
        loadPatients();

        // Clear forms
        setRegName('');
        setRegAge('');
        setRegPhone('');
        setRegAddress('');
        setRegEmergency('');
      } catch (err) {
        setError(err.message || 'Failed to save patient locally.');
      } finally {
        setIsRegistering(false);
      }
      return;
    }

    try {
      // Village is strictly fixed to the nurse's assigned village
      const newPatient = await api.createPatient(patientPayload);
      
      const pEmail = `${newPatient.patient_code.toLowerCase()}@ruralcare.com`;
      const pPass = regPhone || 'password123';
      
      setRegisteredPatient({
        ...newPatient,
        email: pEmail,
        password: pPass,
        _isOffline: false
      });
      setShowRegModal(false);
      loadPatients();
      
      // Clear forms
      setRegName('');
      setRegAge('');
      setRegPhone('');
      setRegAddress('');
      setRegEmergency('');
      setRegVillageId(activeVillage || profile?.village_id || user?.village_id || '');
    } catch (err) {
      // If network failure, queue offline gracefully
      const isNetError = !navigator.onLine || err.message?.includes('Failed to fetch') || err.message?.includes('NetworkError') || err.message?.includes('network');
      if (isNetError) {
        try {
          const offlinePat = await queueOfflinePatient(patientPayload);
          setRegisteredPatient({
            ...offlinePat,
            email: `${offlinePat.patient_code.toLowerCase()}@ruralcare.com`,
            password: regPhone || 'password123',
            _isOffline: true
          });
          setSuccess('Patient saved on this device. Synchronization will occur when the server becomes available.');
          setShowRegModal(false);
          loadPatients();
          setRegName('');
          setRegAge('');
          setRegPhone('');
          setRegAddress('');
          setRegEmergency('');
          return;
        } catch (queueErr) {
          setError(queueErr.message || 'Failed to queue patient offline.');
          return;
        }
      }
      setError(err.message || 'Failed to register patient.');
    } finally {
      setIsRegistering(false);
    }
  };

  const handleOpenVitals = (patient) => {
    setSelectedPatient(patient);
    setVitalsError('');
    setSavingVitals(false);
    setShowVitalsModal(true);
    resetVitals();
  };

  const handleOpenFieldVisit = (patient) => {
    setSelectedPatient(patient);
    setShowFieldVisitModal(true);
  };

  const handleLogVitals = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setVitalsError('');

    const parseNum = (val, isFloat = false) => {
      if (val === '' || val === null || val === undefined) return null;
      const parsed = isFloat ? parseFloat(val) : parseInt(val, 10);
      return isNaN(parsed) ? null : parsed;
    };

    const weightVal = parseNum(vWeight, true);
    const heightVal = parseNum(vHeight, true);
    const sysVal = parseNum(vSystolic);
    const diaVal = parseNum(vDiastolic);
    const hrVal = parseNum(vHeartRate);
    const tempVal = parseNum(vTemp, true);
    const glucVal = parseNum(vGlucose);
    const cholVal = parseNum(vCholesterol);
    const insVal = parseNum(vInsulin);
    const pregVal = parseNum(vPregnancies);

    const validationErrors = [];
    const checkRange = (val, key, required = false) => {
      const bounds = VITAL_LIMITS[key];
      if (val === null) {
        if (required) validationErrors.push(`${bounds.label} is required.`);
        return;
      }
      if (val < bounds.min || val > bounds.max) {
        validationErrors.push(`${bounds.label} must be between ${bounds.min} and ${bounds.max}.`);
      }
    };

    checkRange(weightVal, 'weight', true);
    checkRange(heightVal, 'height', true);
    checkRange(sysVal, 'systolic', true);
    checkRange(diaVal, 'diastolic', true);
    checkRange(hrVal, 'heartRate', true);
    checkRange(tempVal, 'temp', true);
    checkRange(glucVal, 'glucose', true);
    checkRange(cholVal, 'cholesterol', false);
    checkRange(insVal, 'insulin', false);
    if (selectedPatient?.gender === 'Female') {
      checkRange(pregVal, 'pregnancies', false);
    }

    if (sysVal !== null && diaVal !== null && sysVal <= diaVal) {
      validationErrors.push('Systolic BP must be greater than Diastolic BP.');
    }

    if (weightVal !== null && heightVal !== null && heightVal > 0) {
      const hMeters = heightVal / 100.0;
      const bmiCalc = weightVal / (hMeters * hMeters);
      if (bmiCalc < 10 || bmiCalc > 70) {
        validationErrors.push(`Calculated BMI (${bmiCalc.toFixed(1)}) is out of valid clinical range (10–70). Please re-check Weight and Height.`);
      }
    }

    if (validationErrors.length > 0) {
      setVitalsError(validationErrors.join(' '));
      return;
    }

    setSavingVitals(true);
    try {
      const patientId = selectedPatient?.id || selectedPatient?._id;
      if (!patientId) {
        throw new Error('Invalid patient selection.');
      }

      const vitalsPayload = {
        patient_id: String(patientId),
        weight: weightVal,
        height: heightVal,
        systolic_bp: sysVal,
        diastolic_bp: diaVal,
        heart_rate: hrVal,
        temperature: tempVal,
        blood_glucose: glucVal,
        cholesterol: cholVal,
        insulin: insVal,
        pregnancies: selectedPatient?.gender === 'Female' && pregVal !== null ? pregVal : 0,
        smoking_status: vSmoking || 'NEVER',
        symptoms: vSymptoms ? vSymptoms.trim() : null,
        clinical_notes: vNotes ? vNotes.trim() : null
      };

      const isOffline = (typeof navigator !== 'undefined' && !navigator.onLine) || String(patientId).startsWith('temp_pat_');

      if (isOffline) {
        await queueOfflineVitals(vitalsPayload);
        setSuccess('Health record vitals saved on this device. Risk assessment pending server connection.');
        setShowVitalsModal(false);
        resetVitals();
        await updatePendingPatientIds();
        loadPatients();
        return;
      }

      // Online attempt
      try {
        await api.logVitals(vitalsPayload);
        setSuccess('Health record vitals saved and sent to Doctor for clinical review!');
        setShowVitalsModal(false);
        resetVitals();
        loadPatients();
        loadVitalsReminders();
        loadFollowups();
      } catch (netErr) {
        const isNetFail = !navigator.onLine || netErr.message?.includes('Failed to fetch') || netErr.message?.includes('NetworkError') || netErr.message?.includes('network');
        if (isNetFail) {
          await queueOfflineVitals(vitalsPayload);
          setSuccess('Health record vitals saved on this device. Risk assessment pending server connection.');
          setShowVitalsModal(false);
          resetVitals();
          await updatePendingPatientIds();
          loadPatients();
        } else {
          throw netErr;
        }
      }
    } catch (err) {
      const msg = err.message || 'Failed to log health vitals.';
      setVitalsError(msg);
      setError(msg);
    } finally {
      setSavingVitals(false);
    }
  };

  const handleCompleteFollowup = async (id) => {
    try {
      const isOffline = typeof navigator !== 'undefined' && !navigator.onLine;
      if (isOffline) {
        await queueOfflineFollowupUpdate(id, 'COMPLETED');
        setFollowups(prev => prev.map(f => String(f.id || f._id) === String(id) ? { ...f, status: 'COMPLETED', _syncStatus: 'PENDING_SYNC' } : f));
        setSuccess('Follow-up marked completed locally. Will synchronize when online.');
        return;
      }

      try {
        await api.updateFollowupStatus(id, 'COMPLETED');
        setSuccess('Follow-up marked as completed!');
        loadFollowups();
      } catch (netErr) {
        const isNetFail = !navigator.onLine || netErr.message?.includes('Failed to fetch') || netErr.message?.includes('network');
        if (isNetFail) {
          await queueOfflineFollowupUpdate(id, 'COMPLETED');
          setFollowups(prev => prev.map(f => String(f.id || f._id) === String(id) ? { ...f, status: 'COMPLETED', _syncStatus: 'PENDING_SYNC' } : f));
          setSuccess('Follow-up marked completed locally. Will synchronize when online.');
        } else {
          throw netErr;
        }
      }
    } catch (e) {
      setError(e.message || 'Failed to complete follow-up');
    }
  };

  return (
    <div className="main-content">
      <div className="header-bar" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 className="header-title">Nurse Vitals Dashboard</h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', marginTop: '4px' }}>
            Registered patients and vital logs check-in
          </p>
        </div>
        
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <SyncStatusBadge />
          <button className="btn btn-primary" onClick={() => {
            setError('');
            setSuccess('');
            setShowRegModal(true);
          }}>
            <UserPlus size={18} />
            <span>Register Patient</span>
          </button>
        </div>
      </div>

      {typeof navigator !== 'undefined' && !navigator.onLine && (
        <div style={{
          background: '#fffbeb',
          border: '1.5px solid #f59e0b',
          borderRadius: '12px',
          padding: '12px 18px',
          marginBottom: '20px',
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
          color: '#92400e',
          fontSize: '0.9rem',
          boxShadow: '0 2px 8px rgba(245, 158, 11, 0.15)'
        }}>
          <WifiOff size={22} style={{ flexShrink: 0, color: '#d97706' }} />
          <div style={{ flex: 1 }}>
            <strong>Offline Mode Active:</strong> You are currently working without internet connection. You can register patients and log vitals normally. All actions are safely stored on this device and will automatically sync when network is restored.
          </div>
        </div>
      )}

      {success && (
        <div style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '14px 20px',
          background: '#f0fdf4',
          border: '1px solid #86efac',
          borderRadius: '12px',
          marginBottom: '20px',
          color: '#15803d',
          boxShadow: '0 2px 4px rgba(0,0,0,0.02)'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <CheckCircle size={20} color="#16a34a" />
            <span style={{ fontWeight: 600, fontSize: '0.92rem' }}>{success}</span>
          </div>
          <button 
            onClick={() => setSuccess('')} 
            style={{ 
              background: 'transparent', 
              border: 'none', 
              cursor: 'pointer', 
              color: '#15803d', 
              fontWeight: 700, 
              fontSize: '1.1rem',
              padding: '0 8px' 
            }}
            title="Dismiss"
          >
            ✕
          </button>
        </div>
      )}

      {error && (
        <div className="badge badge-danger" style={{ display: 'block', padding: '14px', width: '100%', marginBottom: '20px', borderRadius: '12px', textTransform: 'none', textAlign: 'center' }}>
          {error}
        </div>
      )}

      {/* Field Visit Summary */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '20px', marginBottom: '25px' }}>
        <div className="glass" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '15px' }}>
          <div style={{ padding: '15px', background: 'rgba(59, 130, 246, 0.1)', borderRadius: '12px' }}>
            <Navigation size={24} style={{ color: '#3b82f6' }} />
          </div>
          <div>
            <h3 style={{ fontSize: '1.8rem', fontWeight: 800 }}>{fieldVisits.filter(v => new Date(v.created_at).toDateString() === new Date().toDateString()).length}</h3>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>Today's Visits</p>
          </div>
        </div>
        <div className="glass" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '15px' }}>
          <div style={{ padding: '15px', background: 'rgba(16, 185, 129, 0.1)', borderRadius: '12px' }}>
            <CheckCircle size={24} style={{ color: '#10b981' }} />
          </div>
          <div>
            <h3 style={{ fontSize: '1.8rem', fontWeight: 800 }}>{fieldVisits.filter(v => v.status === 'COMPLETED').length}</h3>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>Completed</p>
          </div>
        </div>
        <div className="glass" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '15px' }}>
          <div style={{ padding: '15px', background: 'rgba(245, 158, 11, 0.1)', borderRadius: '12px' }}>
            <Activity size={24} style={{ color: '#f59e0b' }} />
          </div>
          <div>
            <h3 style={{ fontSize: '1.8rem', fontWeight: 800 }}>{fieldVisits.filter(v => v.status === 'STARTED').length}</h3>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>Pending</p>
          </div>
        </div>
      </div>

      {/* FEATURE 1: Vitals Entry Reminder Section */}
      <div className="glass" style={{ padding: '24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Bell color="var(--primary)" size={20} />
              <h3 className="chart-title" style={{ margin: 0 }}>Vitals Entry Reminders</h3>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.82rem', margin: '4px 0 0 0' }}>
              Patients within your assigned village who need an initial or follow-up vitals recording
            </p>
          </div>
          <button 
            type="button"
            onClick={loadVitalsReminders} 
            className="btn btn-secondary btn-sm"
            disabled={remindersLoading}
            style={{ display: 'flex', alignItems: 'center', gap: '6px' }}
          >
            <RefreshCw size={14} className={remindersLoading ? 'spin' : ''} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Compact Summary KPI Cards */}
        <div className="followup-summary-grid" style={{ marginBottom: '16px' }}>
          <div className="glass kpi-card" style={{ padding: '14px 16px' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.82rem' }}>Total Area Patients</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(14, 165, 233, 0.1)', color: 'var(--primary)', padding: '6px' }}>
                <User size={15} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.4rem', marginTop: '2px' }}>{remindersSummary.total}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '14px 16px', borderLeft: '3px solid #ef4444' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.82rem' }}>Entry Needed</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(239, 68, 68, 0.1)', color: '#ef4444', padding: '6px' }}>
                <Heart size={15} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.4rem', marginTop: '2px', color: '#b91c1c' }}>{remindersSummary.entryNeeded}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '14px 16px', borderLeft: '3px solid #f59e0b' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.82rem' }}>Due for Review</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(245, 158, 11, 0.1)', color: '#f59e0b', padding: '6px' }}>
                <Clock size={15} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.4rem', marginTop: '2px', color: '#b45309' }}>{remindersSummary.dueReview}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '14px 16px', borderLeft: '3px solid #10b981' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.82rem' }}>Recorded</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(16, 185, 129, 0.1)', color: '#10b981', padding: '6px' }}>
                <CheckCircle size={15} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.4rem', marginTop: '2px', color: '#047857' }}>{remindersSummary.recorded}</div>
          </div>
        </div>

        {/* Filters Row */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr auto auto', gap: '10px', alignItems: 'center', marginBottom: '14px' }}>
          <div className="search-bar" style={{ padding: '6px 12px', background: '#ffffff', border: '1px solid var(--border-card)', borderRadius: '8px', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Search size={14} color="var(--text-secondary)" />
            <input 
              type="text" 
              placeholder="Search by patient name, ID, or reminder reason..." 
              value={reminderSearch}
              onChange={(e) => setReminderSearch(e.target.value)}
              style={{ border: 'none', outline: 'none', width: '100%', fontSize: '0.85rem' }}
            />
          </div>

          <div>
            <select
              value={reminderStatusFilter}
              onChange={(e) => setReminderStatusFilter(e.target.value)}
              className="form-control"
              style={{ padding: '6px 10px', fontSize: '0.82rem', background: '#ffffff' }}
            >
              <option value="ALL">All Reminders</option>
              <option value="Entry Needed">Entry Needed</option>
              <option value="Due for Review">Due for Review</option>
              <option value="Recorded">Recorded</option>
            </select>
          </div>

          {(reminderSearch || reminderStatusFilter !== 'ALL') && (
            <div>
              <button
                type="button"
                onClick={() => {
                  setReminderSearch('');
                  setReminderStatusFilter('ALL');
                }}
                className="btn btn-secondary btn-sm"
                style={{ padding: '6px 12px', fontSize: '0.8rem' }}
              >
                Clear
              </button>
            </div>
          )}
        </div>

        {/* Reminders Table */}
        <div className="compact-table-container" style={{ maxHeight: '280px' }}>
          <table className="data-table" style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={{ minWidth: '150px' }}>Patient</th>
                <th style={{ minWidth: '130px' }}>Last Vitals Date</th>
                <th style={{ minWidth: '220px' }}>Reminder Reason</th>
                <th style={{ minWidth: '130px', textAlign: 'center' }}>Status</th>
                <th style={{ minWidth: '120px', textAlign: 'center' }}>Action</th>
              </tr>
            </thead>
            <tbody>
              {filteredReminders.length === 0 ? (
                <tr>
                  <td colSpan="5" style={{ textAlign: 'center', padding: '28px 16px', color: 'var(--text-secondary)' }}>
                    No vitals reminders matching criteria in your assigned area.
                  </td>
                </tr>
              ) : (
                filteredReminders.map((r) => {
                  let badgeClass = 'badge-reminder-recorded';
                  if (r.reminder_status === 'Entry Needed') badgeClass = 'badge-reminder-entry-needed';
                  else if (r.reminder_status === 'Due for Review') badgeClass = 'badge-reminder-due-review';

                  return (
                    <tr key={r.patient_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{r.patient_name}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                          {r.patient_code}
                        </div>
                      </td>
                      <td>
                        {r.last_recorded_at ? (
                          <>
                            <div style={{ fontWeight: 500, fontSize: '0.85rem' }}>
                              {new Date(r.last_recorded_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                            </div>
                            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                              {new Date(r.last_recorded_at).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}
                            </div>
                          </>
                        ) : (
                          <span style={{ fontSize: '0.8rem', color: '#b91c1c', fontStyle: 'italic', fontWeight: 500 }}>
                            No entries recorded
                          </span>
                        )}
                      </td>
                      <td>
                        <div style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>
                          {r.reminder_reason}
                        </div>
                        {r.scheduled_date && (
                          <div style={{ fontSize: '0.74rem', color: 'var(--text-secondary)', marginTop: '2px' }}>
                            Follow-up: {new Date(r.scheduled_date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                          </div>
                        )}
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <span className={`badge ${badgeClass}`} style={{ fontSize: '0.75rem', padding: '4px 8px' }}>
                          {r.reminder_status}
                        </span>
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => {
                            // Find corresponding patient object or construct payload
                            const pObj = patients.find(p => (p.id || p._id) === r.patient_id) || {
                              id: r.patient_id,
                              _id: r.patient_id,
                              name: r.patient_name,
                              patient_code: r.patient_code,
                              village_id: r.village_id
                            };
                            handleOpenVitals(pObj);
                          }}
                          style={{ padding: '4px 10px', fontSize: '0.78rem', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                          title="Log Vitals"
                        >
                          <Heart size={13} style={{ color: '#ffffff' }} />
                          <span>Log Vitals</span>
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Follow-ups Section */}
      <div className="glass" style={{ padding: '24px', marginBottom: '24px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Calendar color="var(--secondary)" />
              <h3 className="chart-title" style={{ margin: 0 }}>My Area Follow-ups</h3>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.82rem', margin: '4px 0 0 0' }}>
              Assigned village follow-up scheduling, due alerts, and patient check-in monitoring
            </p>
          </div>
          <button 
            type="button"
            onClick={loadFollowups} 
            className="btn btn-secondary btn-sm"
            disabled={followupsLoading}
            style={{ display: 'flex', alignItems: 'center', gap: '6px' }}
          >
            <RefreshCw size={14} className={followupsLoading ? 'spin' : ''} />
            <span>Refresh</span>
          </button>
        </div>

        {/* STEP 2: Summary Cards */}
        <div className="followup-summary-grid">
          <div className="glass kpi-card" style={{ padding: '16px' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.85rem' }}>Total Follow-ups</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(14, 165, 233, 0.1)', color: 'var(--primary)' }}>
                <Calendar size={16} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.5rem', marginTop: '4px' }}>{followupSummary.total}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '16px', borderLeft: '3px solid #f97316' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.85rem' }}>Due Today</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(249, 115, 22, 0.1)', color: '#f97316' }}>
                <Clock size={16} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.5rem', marginTop: '4px', color: '#c2410c' }}>{followupSummary.dueToday}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '16px', borderLeft: '3px solid var(--danger)' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.85rem' }}>Overdue</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(239, 68, 68, 0.1)', color: 'var(--danger)' }}>
                <AlertTriangle size={16} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.5rem', marginTop: '4px', color: 'var(--danger)' }}>{followupSummary.overdue}</div>
          </div>

          <div className="glass kpi-card" style={{ padding: '16px', borderLeft: '3px solid var(--secondary)' }}>
            <div className="kpi-header">
              <span style={{ fontSize: '0.85rem' }}>Completed</span>
              <div className="kpi-icon-wrapper" style={{ background: 'rgba(16, 185, 129, 0.1)', color: 'var(--secondary)' }}>
                <CheckCircle2 size={16} />
              </div>
            </div>
            <div className="kpi-val" style={{ fontSize: '1.5rem', marginTop: '4px', color: 'var(--secondary)' }}>{followupSummary.completed}</div>
          </div>
        </div>

        {/* STEP 3: Search and Filters */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '10px', alignItems: 'center', marginBottom: '16px' }}>
          {/* Patient Search */}
          <div style={{ position: 'relative' }}>
            <Search size={15} style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-secondary)' }} />
            <input 
              type="text"
              placeholder="Search patient name or ID..."
              value={followupSearch}
              onChange={(e) => setFollowupSearch(e.target.value)}
              className="form-control"
              style={{ paddingLeft: '34px', paddingTop: '8px', paddingBottom: '8px', fontSize: '0.85rem', width: '100%' }}
            />
          </div>

          {/* Status Filter */}
          <div>
            <select
              value={followupStatus}
              onChange={(e) => setFollowupStatus(e.target.value)}
              className="form-control"
              style={{ paddingTop: '8px', paddingBottom: '8px', fontSize: '0.85rem', width: '100%', background: '#ffffff', cursor: 'pointer' }}
            >
              <option value="ALL">All Active Statuses</option>
              <option value="CRITICAL">Critical Doctor Follow-ups</option>
              <option value="DUE_TODAY">Due Today</option>
              <option value="OVERDUE">Overdue</option>
              <option value="UPCOMING">Upcoming</option>
            </select>
          </div>

          {/* Date Range Inputs */}
          <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
            <input 
              type="date"
              value={followupStartDate}
              onChange={(e) => setFollowupStartDate(e.target.value)}
              title="Start Date"
              className="form-control"
              style={{ padding: '6px 8px', fontSize: '0.8rem', width: '100%', background: '#ffffff' }}
            />
            <span style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>–</span>
            <input 
              type="date"
              value={followupEndDate}
              onChange={(e) => setFollowupEndDate(e.target.value)}
              title="End Date"
              className="form-control"
              style={{ padding: '6px 8px', fontSize: '0.8rem', width: '100%', background: '#ffffff' }}
            />
          </div>

          {/* Reset Filters */}
          {(followupSearch || followupStatus !== 'ALL' || followupStartDate || followupEndDate) && (
            <div>
              <button
                type="button"
                onClick={() => {
                  setFollowupSearch('');
                  setFollowupStatus('ALL');
                  setFollowupStartDate('');
                  setFollowupEndDate('');
                }}
                className="btn btn-secondary btn-sm"
                style={{ padding: '7px 14px', fontSize: '0.82rem' }}
              >
                Clear Filters
              </button>
            </div>
          )}
        </div>
        
        {/* STEP 4 & 5: Compact Table Container with Sticky Header */}
        <div className="compact-table-container">
          <table className="data-table" style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={{ minWidth: '160px' }}>Patient</th>
                <th style={{ minWidth: '180px' }}>Follow-up Reason</th>
                <th style={{ minWidth: '130px' }}>Scheduled Date</th>
                <th style={{ minWidth: '140px', textAlign: 'center' }}>Status</th>
                <th style={{ minWidth: '160px', textAlign: 'center' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredFollowups.length === 0 ? (
                <tr>
                  <td colSpan="5" style={{ textAlign: 'center', padding: '36px 16px', color: 'var(--text-secondary)' }}>
                    No pending follow-ups for your assigned area.
                  </td>
                </tr>
              ) : (
                filteredFollowups.map((fu) => {
                  const compStatus = getFollowupComputedStatus(fu);
                  return (
                    <tr key={fu.id || fu._id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{fu.patient_name || 'Patient'}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                          {fu.patient_code || `ID: ${String(fu.patient_id).slice(-6)}`}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>
                          {fu.reason || fu.notes || 'Routine Clinical Review'}
                        </div>
                        {fu.priority && fu.priority !== 'MEDIUM' && (
                          <span style={{ fontSize: '0.72rem', color: fu.priority === 'HIGH' ? 'var(--danger)' : 'var(--text-secondary)', fontWeight: 600 }}>
                            Priority: {fu.priority}
                          </span>
                        )}
                      </td>
                      <td>
                        <div style={{ fontWeight: 500 }}>
                          {new Date(fu.followup_date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}
                        </div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                          {new Date(fu.followup_date).toLocaleDateString('en-US', { weekday: 'short' })}
                        </div>
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <span className={`badge ${compStatus.badgeClass}`} style={{ fontSize: '0.75rem', padding: '4px 8px' }}>
                          {compStatus.label}
                        </span>
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <div style={{ display: 'flex', gap: '6px', justifyContent: 'center' }}>
                          <button 
                            type="button"
                            className="btn btn-secondary btn-sm" 
                            onClick={() => setSelectedFollowupDetail(fu)}
                            style={{ padding: '4px 10px', fontSize: '0.78rem', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                            title="View Follow-up Details"
                          >
                            <Eye size={13} />
                            <span>Details</span>
                          </button>
                          {fu.status !== 'COMPLETED' && (
                            <button 
                              type="button"
                              className="btn btn-primary btn-sm" 
                              onClick={() => handleCompleteFollowup(fu.id || fu._id)}
                              style={{ padding: '4px 10px', fontSize: '0.78rem', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                              title="Mark as Completed"
                            >
                              <CheckCircle size={13} />
                              <span>Done</span>
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Follow-up Details Modal for Nurse */}
      {selectedFollowupDetail && (
        <div style={{ 
          position: 'fixed', 
          top: 0, 
          left: 0, 
          right: 0, 
          bottom: 0, 
          background: 'rgba(15, 23, 42, 0.4)', 
          backdropFilter: 'blur(4px)', 
          display: 'flex', 
          alignItems: 'center', 
          justifyContent: 'center', 
          zIndex: 9999,
          padding: '20px'
        }}>
          <div className="glass" style={{ background: '#ffffff', maxWidth: '520px', width: '100%', borderRadius: '16px', padding: '24px', boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.1)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', borderBottom: '1px solid var(--border-card)', paddingBottom: '12px' }}>
              <h3 style={{ margin: 0, fontSize: '1.15rem', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Clock size={18} style={{ color: 'var(--primary)' }} />
                Follow-up Details
              </h3>
              <button 
                type="button" 
                onClick={() => setSelectedFollowupDetail(null)} 
                className="btn btn-secondary btn-sm" 
                style={{ padding: '4px 8px', borderRadius: '50%' }}
              >
                <X size={16} />
              </button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', fontSize: '0.88rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Patient:</span>
                <strong>{selectedFollowupDetail.patient_name || 'Patient'} [{selectedFollowupDetail.patient_code || '—'}]</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Scheduled Date:</span>
                <strong>{new Date(selectedFollowupDetail.followup_date).toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Assigned Doctor:</span>
                <strong>{selectedFollowupDetail.doctor_name || 'Doctor'}</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                <span style={{ color: 'var(--text-secondary)' }}>Status:</span>
                <span className={`badge ${getFollowupComputedStatus(selectedFollowupDetail).badgeClass}`}>
                  {getFollowupComputedStatus(selectedFollowupDetail).label}
                </span>
              </div>

              {selectedFollowupDetail.reason && (
                <div style={{ padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                  <div style={{ color: 'var(--text-secondary)', marginBottom: '4px' }}>Reason:</div>
                  <div style={{ fontWeight: 500 }}>{selectedFollowupDetail.reason}</div>
                </div>
              )}

              {selectedFollowupDetail.notes && (
                <div style={{ padding: '10px 12px', background: '#f8fafc', borderRadius: '8px' }}>
                  <div style={{ color: 'var(--text-secondary)', marginBottom: '4px' }}>Clinical Instructions:</div>
                  <div style={{ fontWeight: 500 }}>{selectedFollowupDetail.notes}</div>
                </div>
              )}
            </div>

            <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'space-between', gap: '10px' }}>
              <button 
                type="button" 
                onClick={() => {
                  const pid = selectedFollowupDetail.patient_id;
                  setSelectedFollowupDetail(null);
                  navigate(`/patients/${pid}`);
                }} 
                className="btn btn-secondary btn-sm"
                style={{ padding: '8px 16px', display: 'flex', alignItems: 'center', gap: '6px' }}
              >
                <FileText size={14} />
                <span>Patient Profile & History</span>
              </button>

              <button 
                type="button" 
                onClick={() => setSelectedFollowupDetail(null)} 
                className="btn btn-primary btn-sm"
                style={{ padding: '8px 20px' }}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Search Bar */}
      <div className="glass" style={{ padding: '16px 20px', marginBottom: '25px', display: 'flex', alignItems: 'center', gap: '15px' }}>
        <Search size={20} style={{ color: 'var(--text-secondary)' }} />
        <input 
          type="text" 
          placeholder="Search patients by name, mobile, or code..." 
          className="form-control"
          style={{ border: 'none', background: 'transparent', padding: '5px' }}
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
      </div>

      {/* Patients Table */}
      <div className="glass table-container" style={{ padding: '15px' }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>Patient Code</th>
              <th>Name</th>
              <th>Age / Gender</th>
              <th>Phone</th>
              <th>Village</th>
              <th>Last Risk Level</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {patients.length === 0 ? (
              <tr>
                <td colSpan="7" style={{ textAlign: 'center', padding: '40px', color: 'var(--text-secondary)' }}>
                  No patients found in your area. Use Register button to add one.
                </td>
              </tr>
            ) : (
              patients.map((p) => {
                const pidStr = String(p.id || p._id || '');
                const isOfflinePat = p._isOffline || pidStr.startsWith('temp_pat_') || p._syncStatus === 'PENDING_SYNC';
                const hasPendingQueue = isOfflinePat || pendingPatientIds.has(pidStr) || (p.tempId && pendingPatientIds.has(String(p.tempId)));
                const latestPred = p.predictions && p.predictions.length > 0 ? p.predictions[0] : null;
                const riskClass = latestPred 
                  ? latestPred.risk_level === 'HIGH' ? 'badge-danger' 
                    : latestPred.risk_level === 'MEDIUM' ? 'badge-warning' 
                    : 'badge-success'
                  : 'badge-info';
                
                return (
                  <tr key={p.id || p._id || p.tempId}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <span 
                          style={{ color: 'var(--primary)', fontWeight: 700, cursor: 'pointer', textDecoration: 'underline' }}
                          onClick={() => navigate(`/patients/${p.id || p._id}`)}
                          title="Click to view full health history & trends"
                        >
                          {p.patient_code}
                        </span>
                        {hasPendingQueue && (
                          <span 
                            style={{ 
                              fontSize: '0.65rem', 
                              padding: '2px 6px', 
                              borderRadius: '4px', 
                              background: 'rgba(245, 158, 11, 0.2)', 
                              color: '#f59e0b',
                              border: '1px solid rgba(245, 158, 11, 0.4)',
                              fontWeight: 700,
                              whiteSpace: 'nowrap'
                            }}
                            title="Clinical action saved locally, waiting for server sync"
                          >
                            OFFLINE — PENDING SYNC
                          </span>
                        )}
                      </div>
                    </td>
                    <td>
                      <div 
                        style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}
                        onClick={() => navigate(`/patients/${p.id || p._id}`)}
                        title="Click to view patient profile & history"
                      >
                        <User size={16} style={{ color: 'var(--text-secondary)' }} />
                        <span style={{ fontWeight: 500, color: 'var(--text-primary)' }}>{p.name}</span>
                      </div>
                    </td>
                    <td>{p.age} years / {p.gender}</td>
                    <td>{p.phone || 'N/A'}</td>
                    <td>{typeof p.village === 'object' ? (p.village?.name || 'N/A') : (p.village || p.village_name || 'N/A')}</td>
                    <td>
                      {hasPendingQueue ? (
                        <span className="badge badge-warning" style={{ fontSize: '0.75rem' }}>
                          OFFLINE — PENDING SYNC
                        </span>
                      ) : latestPred ? (
                        <span className={`badge ${riskClass}`}>
                          {`${latestPred.risk_level} (${Math.round(latestPred.probability * 100)}%)`}
                        </span>
                      ) : (
                        <span className="badge badge-info">
                          NO DATA
                        </span>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <button 
                          className="btn btn-secondary btn-sm"
                          style={{ padding: '6px 10px', fontSize: '0.8rem' }}
                          onClick={() => navigate(`/patients/${p.id || p._id}`)}
                          title="View clinical history and trends"
                        >
                          <FileText size={14} style={{ color: 'var(--primary)' }} /> History
                        </button>
                        <button 
                          className="btn btn-secondary btn-sm"
                          style={{ padding: '6px 10px', fontSize: '0.8rem' }}
                          onClick={() => handleOpenVitals(p)}
                        >
                          <Heart size={14} style={{ color: '#ef4444' }} /> Log Vitals
                        </button>
                        <button 
                          className="btn btn-primary btn-sm"
                          style={{ padding: '6px 10px', fontSize: '0.8rem' }}
                          onClick={() => handleOpenFieldVisit(p)}
                        >
                          <Navigation size={14} /> Start Visit
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* MODAL 1: REGISTER PATIENT */}
      {showRegModal && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0,
          background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', zIndex: 1000, padding: '20px'
        }}>
          <div className="glass" style={{ width: '100%', maxWidth: '640px', padding: '30px', maxHeight: '90vh', overflowY: 'auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h2 style={{ fontSize: '1.25rem', fontWeight: 700 }}>Register New Patient</h2>
              <button className="btn btn-secondary" onClick={() => setShowRegModal(false)}>Cancel</button>
            </div>
            
            {error && (
              <div style={{
                background: '#fef2f2',
                border: '1px solid #fecaca',
                color: '#dc2626',
                padding: '10px 14px',
                borderRadius: '8px',
                marginBottom: '16px',
                fontSize: '0.88rem'
              }}>
                {error}
              </div>
            )}

            <form onSubmit={handleRegisterPatient}>
              <div className="form-group">
                <label className="form-label">Full Name <span style={{ color: '#ef4444' }}>*</span></label>
                <input type="text" className="form-control" required value={regName} onChange={(e) => setRegName(e.target.value)} placeholder="Patient's full name" />
              </div>

              <div className="form-row">
                <div className="form-group">
                  <label className="form-label">Age <span style={{ color: '#ef4444' }}>*</span></label>
                  <input type="number" min="0" max="120" step="1" className="form-control" required value={regAge} onChange={(e) => setRegAge(e.target.value)} placeholder="0–120 years" />
                </div>
                <div className="form-group">
                  <label className="form-label">Gender</label>
                  <select className="form-control" value={regGender} onChange={(e) => setRegGender(e.target.value)}>
                    <option value="Male">Male</option>
                    <option value="Female">Female</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
              </div>

              <div className="form-row">
                <div className="form-group">
                  <label className="form-label">Mobile Number</label>
                  <input type="tel" maxLength="10" pattern="[0-9]{10}" className="form-control" placeholder="10-digit number" value={regPhone} onChange={(e) => setRegPhone(e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">Blood Group</label>
                  <select className="form-control" value={regBlood} onChange={(e) => setRegBlood(e.target.value)}>
                    <option value="O+">O+</option>
                    <option value="O-">O-</option>
                    <option value="A+">A+</option>
                    <option value="A-">A-</option>
                    <option value="B+">B+</option>
                    <option value="B-">B-</option>
                    <option value="AB+">AB+</option>
                    <option value="AB-">AB-</option>
                  </select>
                </div>
              </div>

              <div className="form-group">
                <label className="form-label">Full Address</label>
                <textarea className="form-control" rows="2" value={regAddress} onChange={(e) => setRegAddress(e.target.value)} />
              </div>

              <div className="form-group">
                <label className="form-label">Emergency Contact Number</label>
                <input type="tel" maxLength="10" pattern="[0-9]{10}" className="form-control" placeholder="10-digit number" value={regEmergency} onChange={(e) => setRegEmergency(e.target.value)} />
              </div>

              <div className="form-row">
                <div className="form-group">
                  <label className="form-label">Existing Chronic Diseases</label>
                  <input type="text" className="form-control" placeholder="None, Hypertension, Asthma..." value={regDisease} onChange={(e) => setRegDisease(e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">Allergies</label>
                  <input type="text" className="form-control" placeholder="None, Penicillin, Dust..." value={regAllergies} onChange={(e) => setRegAllergies(e.target.value)} />
                </div>
              </div>

              {/* Village Assignment (Fixed to Nurse's Assigned Village) */}
              <div className="form-group" style={{ marginTop: '14px' }}>
                <label className="form-label" style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.9rem', fontWeight: 600 }}>
                  <MapPin size={16} color="var(--primary)" /> Assigned Village Jurisdiction <span style={{ color: '#10b981', fontSize: '0.8rem', fontWeight: 700 }}>(Fixed Jurisdiction)</span>
                </label>
                <div style={{
                  padding: '12px 16px',
                  borderRadius: '10px',
                  background: '#f0fdf4',
                  border: '1.5px solid #86efac',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  boxShadow: '0 1px 3px rgba(0,0,0,0.03)'
                }}>
                  <strong style={{ color: '#166534', fontSize: '1rem' }}>
                    {villages.find(v => String(v.id) === String(profile?.village_id || user?.village_id))?.name || user?.village_name || profile?.village_name || 'Perundurai East'}
                  </strong>
                  <span className="badge badge-success" style={{ padding: '6px 10px', fontSize: '0.75rem', fontWeight: 700 }}>
                    ASSIGNED
                  </span>
                </div>
              </div>

              <button 
                type="submit" 
                className="btn btn-primary" 
                style={{ width: '100%', padding: '12px', marginTop: '15px' }}
                disabled={isRegistering}
              >
                {isRegistering ? 'Creating Profile...' : 'Create Patient Profile'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: REGISTRATION SUCCESS DIALOG */}
      {registeredPatient && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0,
          background: 'rgba(0,0,0,0.65)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', zIndex: 1100, padding: '20px'
        }}>
          <div className="glass" style={{
            width: '100%', maxWidth: '520px', padding: '32px', textAlign: 'center',
            borderRadius: '16px', background: '#ffffff', boxShadow: '0 20px 40px rgba(0,0,0,0.2)'
          }}>
            <div style={{
              width: '64px', height: '64px', borderRadius: '50%',
              background: registeredPatient._isOffline ? '#fef3c7' : '#dcfce7', 
              color: registeredPatient._isOffline ? '#d97706' : '#16a34a', 
              display: 'flex',
              alignItems: 'center', justifyContent: 'center', margin: '0 auto 16px'
            }}>
              {registeredPatient._isOffline ? <WifiOff size={32} /> : <CheckCircle size={36} />}
            </div>

            <h2 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#1e293b', marginBottom: '8px' }}>
              {registeredPatient._isOffline ? 'Patient Saved Locally (Offline)' : 'Patient Profile Created!'}
            </h2>
            <p style={{ color: '#64748b', fontSize: '0.95rem', marginBottom: registeredPatient._isOffline ? '12px' : '24px' }}>
              <strong style={{ color: 'var(--primary)' }}>{registeredPatient.name}</strong> has been {registeredPatient._isOffline ? 'queued offline with temporary ID' : 'registered with ID'} <strong style={{ color: '#0ea5e9' }}>{registeredPatient.patient_code}</strong>.
            </p>

            {registeredPatient._isOffline && (
              <div style={{
                background: '#fffbeb',
                border: '1.5px solid #f59e0b',
                borderRadius: '8px',
                padding: '12px 14px',
                color: '#92400e',
                fontSize: '0.88rem',
                textAlign: 'left',
                marginBottom: '20px',
                lineHeight: 1.4
              }}>
                <strong>Offline Notice:</strong> Patient saved on this device. Synchronization will occur when the server becomes available.
              </div>
            )}

            {/* Credentials Card */}
            <div style={{
              background: '#f8fafc',
              border: '1.5px dashed #cbd5e1',
              borderRadius: '12px',
              padding: '16px 20px',
              textAlign: 'left',
              marginBottom: '24px'
            }}>
              <div style={{ fontSize: '0.8rem', fontWeight: 700, textTransform: 'uppercase', color: '#64748b', marginBottom: '10px' }}>
                Patient Portal Credentials
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
                <span style={{ color: '#64748b', fontSize: '0.88rem' }}>Username / Email:</span>
                <strong style={{ color: '#1e293b', fontSize: '0.9rem', fontFamily: 'monospace' }}>{registeredPatient.email}</strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span style={{ color: '#64748b', fontSize: '0.88rem' }}>Default Password:</span>
                <strong style={{ color: '#1e293b', fontSize: '0.9rem', fontFamily: 'monospace' }}>{registeredPatient.password}</strong>
              </div>
            </div>

            {/* Modal Actions */}
            <div style={{ display: 'flex', gap: '12px' }}>
              <button 
                className="btn btn-secondary" 
                style={{ flex: 1, padding: '12px' }}
                onClick={() => setRegisteredPatient(null)}
              >
                Close
              </button>
              <button 
                className="btn btn-primary" 
                style={{ flex: 1, padding: '12px' }}
                onClick={() => {
                  const p = registeredPatient;
                  setRegisteredPatient(null);
                  handleOpenVitals(p);
                }}
              >
                <Heart size={16} /> Log Vitals Now
              </button>
            </div>
          </div>
        </div>
      )}

      {/* MODAL 2: LOG VITALS AND VIEW PREDICTION */}
      {showVitalsModal && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0,
          background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', zIndex: 1000, padding: '20px'
        }}>
          <div className="glass" style={{ width: '100%', maxWidth: '600px', padding: '30px', maxHeight: '90vh', overflowY: 'auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h2 style={{ fontSize: '1.25rem', fontWeight: 700 }}>
                Log Vitals: <span style={{ color: 'var(--primary)' }}>{selectedPatient?.name} ({selectedPatient?.patient_code})</span>
              </h2>
              <button className="btn btn-secondary" onClick={() => setShowVitalsModal(false)}>Close</button>
            </div>

            <div>
              
              {/* Form Side */}
              <div>
                {typeof navigator !== 'undefined' && !navigator.onLine && (
                  <div style={{
                    background: '#fffbeb',
                    border: '1.5px solid #f59e0b',
                    borderRadius: '8px',
                    padding: '10px 14px',
                    color: '#92400e',
                    fontSize: '0.88rem',
                    marginBottom: '15px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '10px'
                  }}>
                    <WifiOff size={18} style={{ color: '#d97706', flexShrink: 0 }} />
                    <div>
                      <strong>Offline Mode:</strong> When saved, this vital check-in will be stored on this device as <strong>OFFLINE — PENDING SYNC</strong> and automatically sent to the server once online.
                    </div>
                  </div>
                )}
                {vitalsError && (
                  <div className="alert alert-danger" style={{ marginBottom: '15px', padding: '10px 15px', borderRadius: '8px', fontSize: '0.9rem' }}>
                    {vitalsError}
                  </div>
                )}
                <form onSubmit={handleLogVitals}>
                  <div className="form-row">
                    {renderVitalInput("Weight (kg)", "weight", vWeight, setVWeight, "number", "0.1", true)}
                    {renderVitalInput("Height (cm)", "height", vHeight, setVHeight, "number", "1", true)}
                  </div>

                  <div className="form-row">
                    {renderVitalInput("Systolic BP (mmHg)", "systolic", vSystolic, setVSystolic, "number", "1", true)}
                    {renderVitalInput("Diastolic BP (mmHg)", "diastolic", vDiastolic, setVDiastolic, "number", "1", true)}
                  </div>

                  <div className="form-row">
                    {renderVitalInput("Heart Rate (bpm)", "heartRate", vHeartRate, setVHeartRate, "number", "1", true)}
                    {renderVitalInput("Temperature (°F)", "temp", vTemp, setVTemp, "number", "0.1", true, "98.6")}
                  </div>

                  <div className="form-row">
                    {renderVitalInput("Blood Glucose (mg/dL)", "glucose", vGlucose, setVGlucose, "number", "1", true)}
                    {renderVitalInput("Cholesterol (mg/dL)", "cholesterol", vCholesterol, setVCholesterol, "number", "1", false)}
                  </div>

                  <div className="form-row">
                    {renderVitalInput("Insulin Level (Optional)", "insulin", vInsulin, setVInsulin, "number", "1", false)}
                    <div className="form-group">
                      <label className="form-label">Smoking Status</label>
                      <select className="form-control" value={vSmoking} onChange={(e) => setVSmoking(e.target.value)}>
                        <option value="NEVER">Never Smoked</option>
                        <option value="FORMER">Former Smoker</option>
                        <option value="CURRENT">Current Smoker</option>
                      </select>
                    </div>
                  </div>

                  {selectedPatient?.gender === 'Female' && (
                    <div className="form-group">
                      <label className="form-label">Number of Pregnancies</label>
                      <input type="number" min="0" max="20" step="1" className="form-control" value={vPregnancies} onChange={(e) => setVPregnancies(e.target.value)} />
                    </div>
                  )}

                  <div className="form-group">
                    <label className="form-label">Symptoms (Optional)</label>
                    <textarea className="form-control" rows="2" placeholder="Fever, cough, dizziness..." value={vSymptoms} onChange={(e) => setVSymptoms(e.target.value)} />
                  </div>
                  
                  <div className="form-group">
                    <label className="form-label">Clinical Notes (Optional)</label>
                    <textarea className="form-control" rows="2" placeholder="Additional observations..." value={vNotes} onChange={(e) => setVNotes(e.target.value)} />
                  </div>

                  <button 
                    type="submit" 
                    className="btn btn-primary" 
                    disabled={savingVitals}
                    style={{ width: '100%', padding: '12px', marginTop: '15px', fontWeight: 600 }}
                  >
                    {savingVitals 
                      ? 'Saving Health Record...' 
                      : (typeof navigator !== 'undefined' && !navigator.onLine 
                          ? 'Save Health Record (Save Offline)' 
                          : 'Save Health Record')}
                  </button>
                </form>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* MODAL 3: FIELD VISIT GPS */}
      {showFieldVisitModal && selectedPatient && (
        <FieldVisitModal
          patient={selectedPatient}
          user={user}
          onClose={() => setShowFieldVisitModal(false)}
          onComplete={() => {
            setShowFieldVisitModal(false);
            loadFieldVisits();
            setSuccess(`Field visit for ${selectedPatient.name} completed successfully!`);
          }}
        />
      )}
    </div>
  );
};

export default NurseDashboard;
