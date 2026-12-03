import katex from "katex";

interface MathTextProps {
  content: string;
  className?: string;
}

export function MathText({ content, className = "" }: MathTextProps) {
  const tokens = content.split(/(\$\$[\s\S]+?\$\$|\$[^$\n]+?\$)/g);
  return (
    <div className={`whitespace-pre-line ${className}`}>
      {tokens.map((token, idx) => {
        if (token.startsWith("$$") && token.endsWith("$$") && token.length > 4) {
          const html = katex.renderToString(token.slice(2, -2).trim(), {
            displayMode: true,
            throwOnError: false,
          });
          return <span key={idx} className="my-2 block overflow-x-auto" dangerouslySetInnerHTML={{ __html: html }} />;
        }
        if (token.startsWith("$") && token.endsWith("$") && token.length > 2) {
          const html = katex.renderToString(token.slice(1, -1).trim(), {
            displayMode: false,
            throwOnError: false,
          });
          return <span key={idx} dangerouslySetInnerHTML={{ __html: html }} />;
        }
        return <span key={idx}>{token}</span>;
      })}
    </div>
  );
}
