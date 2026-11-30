function Card({ children, className = '' }) {
  return (
    <section
      className={
        'rounded-3xl border border-slate-200 bg-white p-5 shadow-card ' +
        className
      }
    >
      {children}
    </section>
  )
}

export default Card
