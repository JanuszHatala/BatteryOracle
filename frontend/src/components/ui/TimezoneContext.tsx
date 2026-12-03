import React, { createContext, useContext, useState, useCallback } from 'react';
import {
  formatDateTime as formatDateTimeUtil,
  formatDate as formatDateUtil,
  formatTime as formatTimeUtil
} from '../../utils/datetime';

interface TimezoneContextValue {
  deviceTimezone: string;
  setDeviceTimezone: (tz: string) => void;
  formatDateTime: (raw?: string | null, opts?: { includeSeconds?: boolean; includeYear?: boolean }) => string;
  formatDate: (raw?: string | null) => string;
  formatTime: (raw?: string | null) => string;
}

const TimezoneContext = createContext<TimezoneContextValue>({
  deviceTimezone: 'Europe/Warsaw',
  setDeviceTimezone: () => {},
  formatDateTime: (raw, opts) => formatDateTimeUtil(raw, 'Europe/Warsaw', opts),
  formatDate: (raw) => formatDateUtil(raw, 'Europe/Warsaw'),
  formatTime: (raw) => formatTimeUtil(raw, 'Europe/Warsaw')
});

export const TimezoneProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [deviceTimezone, setDeviceTimezoneState] = useState<string>('Europe/Warsaw');

  const setDeviceTimezone = useCallback((tz: string) => {
    const clean = (tz || '').trim();
    if (clean) {
      setDeviceTimezoneState(clean);
    }
  }, []);

  const formatDateTime = useCallback(
    (raw?: string | null, opts?: { includeSeconds?: boolean; includeYear?: boolean }) =>
      formatDateTimeUtil(raw, deviceTimezone, opts),
    [deviceTimezone]
  );

  const formatDate = useCallback(
    (raw?: string | null) => formatDateUtil(raw, deviceTimezone),
    [deviceTimezone]
  );

  const formatTime = useCallback(
    (raw?: string | null) => formatTimeUtil(raw, deviceTimezone),
    [deviceTimezone]
  );

  return (
    <TimezoneContext.Provider
      value={{ deviceTimezone, setDeviceTimezone, formatDateTime, formatDate, formatTime }}
    >
      {children}
    </TimezoneContext.Provider>
  );
};

export const useTimezone = () => useContext(TimezoneContext);
