export type FaqItem = { q: string; a: string };

/** Visible FAQ. The same items feed the FAQPage structured data, so the page and the markup always match. */
export function Faq({ id, title, items }: { id: string; title: string; items: FaqItem[] }) {
  return (
    <section aria-labelledby={id} className="mx-auto max-w-3xl px-5 py-20 sm:px-8">
      <h2 id={id} className="text-3xl font-semibold sm:text-4xl">
        {title}
      </h2>
      <dl className="mt-10 divide-y divide-line border-y border-line">
        {items.map((item) => (
          <div key={item.q} className="py-6">
            <dt className="font-display text-lg font-semibold">{item.q}</dt>
            <dd className="mt-2 text-[15px] text-slate">{item.a}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function faqSchema(items: FaqItem[]) {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: items.map((item) => ({
      "@type": "Question",
      name: item.q,
      acceptedAnswer: { "@type": "Answer", text: item.a },
    })),
  };
}
