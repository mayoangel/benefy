import { useEffect, type ReactNode } from 'react';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faCheck } from '@fortawesome/free-solid-svg-icons';

export type AuthStep = {
  label: string;
  state: 'complete' | 'current' | 'upcoming';
};

type AuthPanelProps = {
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  legal?: ReactNode;
  progress?: {
    steps: AuthStep[];
    current: number;
    label?: string;
  };
  className?: string;
};

export function AuthPanel({
  title,
  description,
  children,
  footer,
  legal = '© 2026 Benefy',
  progress,
  className = '',
}: AuthPanelProps) {
  useEffect(() => {
    const previous = document.title;
    document.title = `${title} | Benefy`;
    return () => {
      document.title = previous;
    };
  }, [title]);

  return (
    <div className={`auth-panel${className ? ` ${className}` : ''}`}>
      <header className="auth-panel-head">
        <h1 id="auth-form-title" tabIndex={-1}>{title}</h1>
        {description ? <p>{description}</p> : null}
      </header>
      {progress ? (
        <AuthProgress
          steps={progress.steps}
          current={progress.current}
          label={progress.label}
        />
      ) : null}
      {children}
      {footer ? <div className="auth-panel-footer">{footer}</div> : null}
      {legal ? <p className="auth-legal">{legal}</p> : null}
    </div>
  );
}

export function AuthProgress({
  steps,
  current,
  label = 'Progreso del registro',
}: {
  steps: AuthStep[];
  current: number;
  label?: string;
}) {
  return (
    <div className="auth-progress" role="group" aria-label={label}>
      <ol>
        {steps.map((step, index) => (
          <li
            key={step.label}
            className={`auth-step is-${step.state}`}
            aria-current={index === current ? 'step' : undefined}
          >
            <span className="auth-step-dot" aria-hidden="true">
              {step.state === 'complete' ? <FontAwesomeIcon icon={faCheck} /> : index + 1}
            </span>
            <span className="auth-step-label">{step.label}</span>
            {step.state === 'complete' ? <span className="auth-sr-only">Completado</span> : null}
          </li>
        ))}
      </ol>
      <span className="auth-progress-caption" aria-hidden="true">
        Paso {current + 1} de {steps.length}
      </span>
    </div>
  );
}
