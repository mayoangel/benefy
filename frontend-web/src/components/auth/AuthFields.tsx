import {
  forwardRef,
  useId,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
} from 'react';
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome';
import { faEye, faEyeSlash } from '@fortawesome/free-solid-svg-icons';

type AuthFieldProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> & {
  id: string;
  label: string;
  labelAction?: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  leadingIcon?: ReactNode;
  trailing?: ReactNode;
  inputClassName?: string;
};

export const AuthField = forwardRef<HTMLInputElement, AuthFieldProps>(
  function AuthField(
    {
      id,
      label,
      labelAction,
      hint,
      error,
      leadingIcon,
      trailing,
      inputClassName = '',
      className = '',
      ...inputProps
    },
    ref,
  ) {
    const hintId = useId();
    const errorId = useId();
    const describedBy = [
      hint ? hintId : null,
      error ? errorId : null,
    ].filter(Boolean).join(' ') || undefined;

    return (
      <div className={`auth-field${error ? ' has-error' : ''}${className ? ` ${className}` : ''}`}>
        {labelAction ? (
          <div className="auth-label-row">
            <label htmlFor={id}>{label}</label>
            {labelAction}
          </div>
        ) : (
          <label htmlFor={id}>{label}</label>
        )}
        <div className={`auth-control${leadingIcon ? ' has-icon' : ''}${trailing ? ' has-action' : ''}`}>
          {leadingIcon ? (
            <span className="auth-control-icon" aria-hidden="true">
              {leadingIcon}
            </span>
          ) : null}
          <input
            {...inputProps}
            ref={ref}
            id={id}
            aria-invalid={error ? true : undefined}
            aria-describedby={describedBy}
            className={`auth-input${inputClassName ? ` ${inputClassName}` : ''}`}
          />
          {trailing}
        </div>
        {hint ? <p className="auth-field-hint" id={hintId}>{hint}</p> : null}
        {error ? <p className="auth-field-error" id={errorId} role="alert">{error}</p> : null}
      </div>
    );
  },
);

type AuthPasswordFieldProps = Omit<AuthFieldProps, 'type' | 'trailing'>;

export const AuthPasswordField = forwardRef<HTMLInputElement, AuthPasswordFieldProps>(
  function AuthPasswordField(props, ref) {
    const [visible, setVisible] = useState(false);
    return (
      <AuthField
        {...props}
        ref={ref}
        type={visible ? 'text' : 'password'}
        trailing={(
          <button
            className="auth-eye"
            type="button"
            aria-label={visible ? 'Ocultar contraseña' : 'Mostrar contraseña'}
            aria-pressed={visible}
            onClick={() => setVisible((value) => !value)}
          >
            <FontAwesomeIcon icon={visible ? faEyeSlash : faEye} aria-hidden="true" />
          </button>
        )}
      />
    );
  },
);

type AuthCheckboxProps = {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
  error?: string | null;
};

export function AuthCheckbox({
  id,
  checked,
  onChange,
  children,
  error,
}: AuthCheckboxProps) {
  const errorId = useId();
  return (
    <div className="auth-checkbox-wrap">
      <label className={`auth-checkbox${error ? ' has-error' : ''}`} htmlFor={id}>
        <input
          id={id}
          name={id}
          type="checkbox"
          checked={checked}
          onChange={(event) => onChange(event.target.checked)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
        />
        <span>{children}</span>
      </label>
      {error ? <p className="auth-field-error" id={errorId} role="alert">{error}</p> : null}
    </div>
  );
}
