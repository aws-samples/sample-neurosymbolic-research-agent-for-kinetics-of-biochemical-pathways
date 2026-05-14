import DOMPurify from "dompurify";

interface SafeHtmlProps {
  html: string;
  className?: string;
  style?: React.CSSProperties;
}

/**
 * Renders sanitized HTML content safely.
 *
 * All HTML is passed through DOMPurify before rendering to strip
 * scripts, event handlers, and other XSS vectors.
 *
 * @see https://www.aristotle.a2z.com/implementations/324
 * @see https://www.aristotle.a2z.com/recommendations/189
 *
 * Security: This component is the ONLY place in the app that uses
 * dangerouslySetInnerHTML. All HTML rendered here is sanitized via
 * DOMPurify which is an approved remediation for bosco/react-dangerouslysetinnerhtml.
 */
// eslint-disable-next-line react/no-danger -- Sanitized via DOMPurify; see Aristotle rec 189
export function SafeHtml({ html, className, style }: SafeHtmlProps) {
  const clean = DOMPurify.sanitize(html, {
    ADD_TAGS: ["details", "summary"],
    ADD_ATTR: ["open"],
    ALLOW_DATA_ATTR: false,
  });

  return (
    <div
      className={className}
      style={style}
      // nosemgrep: react-dangerouslysetinnerhtml
      // nosec: HTML is sanitized via DOMPurify above
      dangerouslySetInnerHTML={{ __html: clean }}
    />
  );
}
