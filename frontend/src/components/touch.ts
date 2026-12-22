import { useEffect, useState } from 'react'

/** Till touch mode (like SQL-POS "Touch Mode"): on by itself on touch screens, switchable on the till, remembered per device. */
const KEY = 'msb.pos.touch'
const EVENT = 'msb-touch-mode'
const detect = () => typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches

export const getTouchMode = (): boolean => {
  const v = localStorage.getItem(KEY)
  return v === null ? !!detect() : v === '1'
}

export const setTouchMode = (on: boolean) => {
  localStorage.setItem(KEY, on ? '1' : '0')
  window.dispatchEvent(new Event(EVENT))
}

export function useTouchMode(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(getTouchMode)
  useEffect(() => {
    const f = () => setOn(getTouchMode())
    window.addEventListener(EVENT, f); return () => window.removeEventListener(EVENT, f)
  }, [])
  return [on, setTouchMode]
}
