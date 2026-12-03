import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import {
  faCircleCheck,
  faCircleExclamation,
  faCircleInfo,
} from '@fortawesome/free-solid-svg-icons';

type Tone = 'error' | 'success' | 'info';

export function AuthAlert({
  tone = 'error',
  children,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  title?: string;
}) {
  const icon = tone === 'success' ? faCircleCheck : tone === 'info' ? faCircleInfo : faCircleExclamation;
  return (
    <div
      className={`auth-alert auth-alert--${tone}`}
      role={tone === 'error' ? 'alert' : 'status'}
    >
      <FontAwesomeIcon icon={icon} aria-hidden="true" />
      <div>
        {title ? <strong>{title}</strong> : null}
        <p>{children}</p>
      </div>
    </div>
  );
}

type AuthSubmitProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  loading?: boolean;
  loadingLabel?: string;
  icon?: ReactNode;
};

export function AuthSubmit({
  loading = false,
  loadingLabel,
  icon,
  children,
  className = '',
  disabled,
  ...props
}: AuthSubmitProps) {
  return (
    <button
      {...props}
      type={props.type ?? 'submit'}
      className={`auth-submit${className ? ` ${className}` : ''}`}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
    >
      {loading ? <span className="auth-spinner" aria-hidden="true" /> : icon}
      <span>{loading ? loadingLabel ?? 'Guardando…' : children}</span>
    </button>
  );
}

export function AuthStatus({
  tone = 'info',
  title,
  children,
  icon,
}: {
  tone?: Tone;
  title: string;
  children: ReactNode;
  icon?: ReactNode;
}) {
  const fallbackIcon = tone === 'success' ? faCircleCheck : tone === 'error' ? faCircleExclamation : faCircleInfo;
  return (
    <div className={`auth-status auth-status--${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <span className="auth-status-icon" aria-hidden="true">
        {icon ?? <FontAwesomeIcon icon={fallbackIcon} />}
      </span>
      <h2>{title}</h2>
      <div className="auth-status-body">{children}</div>
    </div>
  );
}
