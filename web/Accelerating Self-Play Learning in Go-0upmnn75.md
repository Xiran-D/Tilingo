# Accelerating Self-Play Learning in Go
URL: https://arxiv.org/html/1902.10565v5
David J. Wu ††thanks: email:lightvector@gmail.com. Many thanks to Craig Falls, David Parkes, James Somers, and numerous others for their kind feedback and advice on this work.
###### Abstract
By introducing several improvements to the AlphaZero process and architecture, we greatly accelerate self-play learning in Go, achieving a 50x reduction in computation over comparable methods. Like AlphaZero and replications such as ELF OpenGo and Leela Zero, our bot KataGo only learns from neural-net-guided Monte Carlo tree search self-play. But whereas AlphaZero required thousands of TPUs over several days and ELF required thousands of GPUs over two weeks, KataGo surpasses ELF’s final model after only 19 days on fewer than 30 GPUs. Much of the speedup involves non-domain-specific improvements that might directly transfer to other problems. Further gains from domain-specific techniques reveal the remaining efficiency gap between the best methods and purely general methods such as AlphaZero. Our work is a step towards making learning in state spaces as large as Go possible without large-scale computational resources.
## 1 Introduction
In 2017, DeepMind’s AlphaGoZero demonstrated that it was possible to achieve superhuman performance in Go without reliance on human strategic knowledge or preexisting data \[[18](#bib.bib18)\]. Subsequently, DeepMind’s AlphaZero achieved comparable results in Chess and Shogi. However, the amount of computation required was large, with DeepMind’s main reported run for Go using 5000 TPUs for several days, totaling about 41 TPU-years \[[17](#bib.bib17)\]. Similarly ELF OpenGo, a replication by Facebook, used 2000 V100 GPUs for about 13-14 days11 1 Although ELF’s training run lasted about 16 days, its final model was chosen from a point slightly prior to the end of the run., or about 74 GPU-years, to reach top levels of performance \[[19](#bib.bib19)\].
In this paper, we introduce several new techniques to improve the efficiency of self-play learning, while also reviving some pre-AlphaZero ideas in computer Go and newly applying them to the AlphaZero process. Although our bot KataGo uses some domain-specific features and optimizations, it still starts from random play and makes no use of outside strategic knowledge or preexisting data. It surpasses the strength of ELF OpenGo after training on about 27 V100 GPUs for 19 days, a total of about 1.4 GPU-years, or about a factor of 50 reduction. And by a conservative comparison, KataGo is also at least an order of magnitude more efficient than the multi-year-long online distributed training project Leela Zero \[[14](#bib.bib14)\]. Our code is open-source, and superhuman trained models and data from our main run are available online22 2 https://github.com/lightvector/KataGo. Using our code, it is possible to reach strong or top human amateur strength starting from nothing on even single GPUs in mere days, and several people have in fact already done so..
We make two main contributions:
First, we present a variety of domain-independent improvements that might directly transfer to other AlphaZero-like learning or to reinforcement learning more generally. These include: (1) a new technique of _playout cap randomization_ to improve the balance of data for different targets in the AlphaZero process, (2) a new technique of _policy target pruning_ that improves policy training by decoupling it from exploration in MCTS, (3) the addition of a _global-pooling_ mechanism to the neural net, agreeing with research elsewhere on global context in image tasks such as by Hu et al. (2018) \[[8](#bib.bib8)\], and (4) a revived idea from supervised learning in Go to add _auxiliary policy targets_ from future actions tried by Tian and Zhu (2016) \[[20](#bib.bib20)\], which we find transfers easily to self-play and could apply widely to other problems in reinforcement learning.
Second, our work serves as a case study that there is still a significant efficiency gap between AlphaZero’s methods and what is possible from self-play. We find nontrivial further gains from some domain-specific methods. These include _auxiliary ownership and score targets_ (similar to those in Wu et al. 2018 \[[22](#bib.bib22)\]) and which actually also suggest a much more general meta-learning heuristic: that predicting subcomponents of desired targets can greatly improve training. We also find that adding some game-specific input features still significantly improves learning, indicating that though AlphaZero succeeds without them, it is also far from obsoleting them.
In Section [2](#S2 "2 Basic Architecture and Parameters ‣ Accelerating Self-Play Learning in Go") we summarize our architecture. In Sections [3](#S3 "3 Major General Improvements ‣ Accelerating Self-Play Learning in Go") and [4](#S4 "4 Major Domain-Specific Improvements ‣ Accelerating Self-Play Learning in Go") we outline the general techniques of _playout cap randomization_, _policy target pruning_, _global-pooling_, and _auxiliary policy targets_, followed by domain-specific improvements including _ownership and score targets_ and input features. In Section [5](#S5 "5 Results ‣ Accelerating Self-Play Learning in Go") we present our data, including comparison runs showing how these techniques each improve learning and all similarly contribute to the final result.
## 2 Basic Architecture and Parameters
Although varying in many minor details, KataGo’s overall architecture resembles the AlphaGoZero and AlphaZero architectures \[[18](#bib.bib18), [17](#bib.bib17)\].
KataGo plays games against itself using Monte-Carlo tree search (MCTS) guided by a neural net to generate training data. Search consists of growing a game tree by repeated playouts. Playouts start from the root and descend the tree, at each node <math id="S2.p2.m1" alttext="n" display="inline" intent=":literal">
<semantics>
<mi>n</mi>
<annotation encoding="application/x-tex">n</annotation>
</semantics>
</math> choosing the child <math id="S2.p2.m2" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> that maximizes:
<table id="S2.Ex1">
<tbody>
<tr>
<td>
</td>
<td>
<math id="S2.Ex1.m1" alttext="\text{PUCT}(c)=V(c)+c_{\text{PUCT}}P(c)\frac{\sqrt{\sum_{c^{\prime}}N(c^{\prime})}}{1+N(c)}" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<mtext>PUCT</mtext>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>+</mo>
<mrow>
<msub>
<mi>c</mi>
<mtext>PUCT</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mi>P</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mfrac>
<msqrt>
<mrow>
<msub>
<mo>∑</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
</msub>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</msqrt>
<mrow>
<mn>1</mn>
<mo>+</mo>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</mfrac>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\text{PUCT}(c)=V(c)+c_{\text{PUCT}}P(c)\frac{\sqrt{\sum_{c^{\prime}}N(c^{\prime})}}{1+N(c)}</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="S2.p2.m3" alttext="V(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">V(c)</annotation>
</semantics>
</math> is the average predicted utility of all nodes in <math id="S2.p2.m4" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math>’s subtree, <math id="S2.p2.m5" alttext="P(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>P</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">P(c)</annotation>
</semantics>
</math> is the policy prior of <math id="S2.p2.m6" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> from the neural net, <math id="S2.p2.m7" alttext="N(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">N(c)</annotation>
</semantics>
</math> is the number of playouts previously sent through child <math id="S2.p2.m8" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math>, and <math id="S2.p2.m9" alttext="c_{\text{PUCT}}=1.1" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mtext>PUCT</mtext>
</msub>
<mo>=</mo>
<mn>1.1</mn>
</mrow>
<annotation encoding="application/x-tex">c_{\text{PUCT}}=1.1</annotation>
</semantics>
</math>. Upon reaching the end of the tree and finding that the next chosen child is not allocated, the playout terminates by appending that single child to the tree.33 3 When <math id="footnotex3.m1a" alttext="N(c)=0" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mn>0</mn>
</mrow>
<annotation encoding="application/x-tex">N(c)=0</annotation>
</semantics>
</math> and <math id="footnotex3.m2a" alttext="V(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">V(c)</annotation>
</semantics>
</math> is undefined, unlike AlphaZero but like Leela Zero, we define: <math id="footnotex3.m3a" alttext="V(c)=V(n)-c_{\text{FPU}}\sqrt{P_{\text{explored}}}" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>n</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>−</mo>
<mrow>
<msub>
<mi>c</mi>
<mtext>FPU</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<msqrt>
<msub>
<mi>P</mi>
<mtext>explored</mtext>
</msub>
</msqrt>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">V(c)=V(n)-c_{\text{FPU}}\sqrt{P_{\text{explored}}}</annotation>
</semantics>
</math> where <math id="footnotex3.m4a" alttext="P_{\text{explored}}=\sum_{c^{\prime}|N(c^{\prime})&gt;0}P(c^{\prime})" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>P</mi>
<mtext>explored</mtext>
</msub>
<mo rspace="0.111em">=</mo>
<mrow>
<msub>
<mo>∑</mo>
<mrow>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo fence="false">|</mo>
<mrow>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>&gt;</mo>
<mn>0</mn>
</mrow>
</mrow>
</msub>
<mrow>
<mi>P</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">P_{\text{explored}}=\sum_{c^{\prime}|N(c^{\prime})&gt;0}P(c^{\prime})</annotation>
</semantics>
</math> is the total policy of explored children and <math id="footnotex3.m5a" alttext="c_{\text{FPU}}=0.2" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mtext>FPU</mtext>
</msub>
<mo>=</mo>
<mn>0.2</mn>
</mrow>
<annotation encoding="application/x-tex">c_{\text{FPU}}=0.2</annotation>
</semantics>
</math> is a “first-play-urgency” reduction coefficient, except <math id="footnotex3.m6a" alttext="c_{\text{FPU}}=0" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mtext>FPU</mtext>
</msub>
<mo>=</mo>
<mn>0</mn>
</mrow>
<annotation encoding="application/x-tex">c_{\text{FPU}}=0</annotation>
</semantics>
</math> at the root if Dirichlet noise is enabled.
Like AlphaZero, to aid discovery of unexpected moves, KataGo adds noise to the policy prior at the root:
<table id="S2.Ex2">
<tbody>
<tr>
<td>
</td>
<td>
<math id="S2.Ex2.m1" alttext="P(c)=0.75P_{\text{raw}}(c)+0.25\,\eta" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>P</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mrow>
<mn>0.75</mn>
<mo lspace="0em" rspace="0em">​</mo>
<msub>
<mi>P</mi>
<mtext>raw</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>+</mo>
<mrow>
<mn>0.25</mn>
<mo lspace="0.170em" rspace="0em">​</mo>
<mi>η</mi>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">P(c)=0.75P_{\text{raw}}(c)+0.25\,\eta</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="S2.p3.m1" alttext="\eta" display="inline" intent=":literal">
<semantics>
<mi>η</mi>
<annotation encoding="application/x-tex">\eta</annotation>
</semantics>
</math> is a draw from a Dirichlet distribution on legal moves with parameter <math id="S2.p3.m2" alttext="\alpha=0.03*19^{2}/\text{N}(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>α</mi>
<mo>=</mo>
<mrow>
<mrow>
<mrow>
<mn>0.03</mn>
<mo lspace="0.222em" rspace="0.222em">∗</mo>
<msup>
<mn>19</mn>
<mn>2</mn>
</msup>
</mrow>
<mo>/</mo>
<mtext>N</mtext>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\alpha=0.03*19^{2}/\text{N}(c)</annotation>
</semantics>
</math> where <math id="S2.p3.m3" alttext="N" display="inline" intent=":literal">
<semantics>
<mi>N</mi>
<annotation encoding="application/x-tex">N</annotation>
</semantics>
</math> is the total number of legal moves. This matches AlphaZero’s <math id="S2.p3.m4" alttext="\alpha=0.03" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>α</mi>
<mo>=</mo>
<mn>0.03</mn>
</mrow>
<annotation encoding="application/x-tex">\alpha=0.03</annotation>
</semantics>
</math> on the empty <math id="S2.p3.m5" alttext="19\times 19" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>19</mn>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<mn>19</mn>
</mrow>
<annotation encoding="application/x-tex">19\times 19</annotation>
</semantics>
</math> Go board while scaling to other sizes. KataGo also applies a softmax temperature at the root of <math id="S2.p3.m6" alttext="1.03" display="inline" intent=":literal">
<semantics>
<mn>1.03</mn>
<annotation encoding="application/x-tex">1.03</annotation>
</semantics>
</math>, an idea to improve policy convergence stability from SAI, another AlphaGoZero replication \[[13](#bib.bib13)\] .
The neural net guiding search is a convolutional residual net with a _preactivation_ architecture \[[7](#bib.bib7)\], with a trunk of <math id="S2.p4.m1" alttext="b" display="inline" intent=":literal">
<semantics>
<mi>b</mi>
<annotation encoding="application/x-tex">b</annotation>
</semantics>
</math> residual blocks with <math id="S2.p4.m2" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> channels. Similar to Leela Zero \[[14](#bib.bib14)\], KataGo began with small nets and progressively increased their size, concurrently training the next larger size on the same data and switching when its average loss caught up to the smaller size. In KataGo’s main 19-day run, <math id="S2.p4.m3" alttext="(b,c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mi>b</mi>
<mo>,</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(b,c)</annotation>
</semantics>
</math> began at <math id="S2.p4.m4" alttext="(6,96)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mn>6</mn>
<mo>,</mo>
<mn>96</mn>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(6,96)</annotation>
</semantics>
</math> and switched to <math id="S2.p4.m5" alttext="(10,128)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mn>10,128</mn>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(10,128)</annotation>
</semantics>
</math>, <math id="S2.p4.m6" alttext="(15,192)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mn>15,192</mn>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(15,192)</annotation>
</semantics>
</math>, and <math id="S2.p4.m7" alttext="(20,256)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mn>20,256</mn>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(20,256)</annotation>
</semantics>
</math>, at roughly 0.75 days, 1.75 days, and 7.5 days, respectively. The final size matches that of AlphaZero and ELF.
The neural net has several output heads. Sampling positions from the self-play games, a _policy_ head predicts probable good moves while a _game outcome value head_ predicts if the game was ultimately won or lost. The loss function is:
<table id="S2.Ex3">
<tbody>
<tr>
<td>
</td>
<td>
<math id="S2.Ex3.m1" alttext="L=-c_{\text{g}}\sum_{r}z(r)\log(\hat{z}(r))-\sum_{m}\pi(m)\log(\hat{\pi}(m))+c_{L2}||\theta||^{2}" display="block" intent=":literal">
<semantics>
<mrow>
<mi>L</mi>
<mo rspace="0em">=</mo>
<mo lspace="0em">−</mo>
<msub>
<mi>c</mi>
<mtext>g</mtext>
</msub>
<munder>
<mo movablelimits="false">∑</mo>
<mi>r</mi>
</munder>
<mi>z</mi>
<mrow>
<mo stretchy="false">(</mo>
<mi>r</mi>
<mo rspace="0.167em" stretchy="false">)</mo>
</mrow>
<mi>log</mi>
<mrow>
<mo stretchy="false">(</mo>
<mover accent="true">
<mi>z</mi>
<mo>^</mo>
</mover>
<mrow>
<mo stretchy="false">(</mo>
<mi>r</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mo rspace="0.055em">−</mo>
<munder>
<mo movablelimits="false">∑</mo>
<mi>m</mi>
</munder>
<mi>π</mi>
<mrow>
<mo stretchy="false">(</mo>
<mi>m</mi>
<mo rspace="0.167em" stretchy="false">)</mo>
</mrow>
<mi>log</mi>
<mrow>
<mo stretchy="false">(</mo>
<mover accent="true">
<mi>π</mi>
<mo>^</mo>
</mover>
<mrow>
<mo stretchy="false">(</mo>
<mi>m</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mo>+</mo>
<msub>
<mi>c</mi>
<mrow>
<mi>L</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mn>2</mn>
</mrow>
</msub>
<mo fence="false" rspace="0.167em" stretchy="false">|</mo>
<mo fence="false" rspace="0.167em" stretchy="false">|</mo>
<mi>θ</mi>
<mo fence="false" rspace="0.167em" stretchy="false">|</mo>
<msup>
<mo fence="false" stretchy="false">|</mo>
<mn>2</mn>
</msup>
</mrow>
<annotation encoding="application/x-tex">L=-c_{\text{g}}\sum_{r}z(r)\log(\hat{z}(r))-\sum_{m}\pi(m)\log(\hat{\pi}(m))+c_{L2}||\theta||^{2}</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="S2.p5.m1" alttext="r\in\{\text{win},\text{loss}\}" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>r</mi>
<mo>∈</mo>
<mrow>
<mo stretchy="false">{</mo>
<mrow>
<mtext>win</mtext>
<mo>,</mo>
<mtext>loss</mtext>
</mrow>
<mo stretchy="false">}</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">r\in\{\text{win},\text{loss}\}</annotation>
</semantics>
</math> is the outcome for the current player, <math id="S2.p5.m2" alttext="z" display="inline" intent=":literal">
<semantics>
<mi>z</mi>
<annotation encoding="application/x-tex">z</annotation>
</semantics>
</math> is a one-hot encoding of it, <math id="S2.p5.m3" alttext="\hat{z}" display="inline" intent=":literal">
<semantics>
<mover accent="true">
<mi>z</mi>
<mo>^</mo>
</mover>
<annotation encoding="application/x-tex">\hat{z}</annotation>
</semantics>
</math> is the neural net’s prediction of <math id="S2.p5.m4" alttext="z" display="inline" intent=":literal">
<semantics>
<mi>z</mi>
<annotation encoding="application/x-tex">z</annotation>
</semantics>
</math>, <math id="S2.p5.m5" alttext="m" display="inline" intent=":literal">
<semantics>
<mi>m</mi>
<annotation encoding="application/x-tex">m</annotation>
</semantics>
</math> ranges over the set of possible moves, <math id="S2.p5.m6" alttext="\pi" display="inline" intent=":literal">
<semantics>
<mi>π</mi>
<annotation encoding="application/x-tex">\pi</annotation>
</semantics>
</math> is a target policy distribution derived from the playouts of the MCTS search, <math id="S2.p5.m7" alttext="\hat{\pi}" display="inline" intent=":literal">
<semantics>
<mover accent="true">
<mi>π</mi>
<mo>^</mo>
</mover>
<annotation encoding="application/x-tex">\hat{\pi}</annotation>
</semantics>
</math> is the prediction of <math id="S2.p5.m8" alttext="\pi" display="inline" intent=":literal">
<semantics>
<mi>π</mi>
<annotation encoding="application/x-tex">\pi</annotation>
</semantics>
</math>, <math id="S2.p5.m9" alttext="c_{L2}=\text{3e-5}" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mrow>
<mi>L</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mn>2</mn>
</mrow>
</msub>
<mo>=</mo>
<mtext>3e-5</mtext>
</mrow>
<annotation encoding="application/x-tex">c_{L2}=\text{3e-5}</annotation>
</semantics>
</math> sets an L2 penalty on the model parameters <math id="S2.p5.m10" alttext="\theta" display="inline" intent=":literal">
<semantics>
<mi>θ</mi>
<annotation encoding="application/x-tex">\theta</annotation>
</semantics>
</math>, and <math id="S2.p5.m11" alttext="c_{\text{g}}=1.5" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mtext>g</mtext>
</msub>
<mo>=</mo>
<mn>1.5</mn>
</mrow>
<annotation encoding="application/x-tex">c_{\text{g}}=1.5</annotation>
</semantics>
</math> is a scaling constant. As described in later sections, we also add additional terms corresponding to other heads that predict auxiliary targets.
Training uses stochastic gradient descent with a momentum decay of 0.9 and a batch size of 256 (the largest size fitting on one GPU). It uses a fixed per-sample learning rate of 6e-5, except that the first 5 million samples (merely a few percent of the total steps) use a rate of 2e-5 to reduce instability from early large gradients. In KataGo’s main run, the per-sample learning rate was also dropped to 6e-6 starting at about 17.5 days to maximize final strength. Samples are drawn uniformly from a growing moving window of the most recent data, with window size beginning at 250,000 samples and increasing to about 22 million by the end of the main run. See Appendix C for details.
Training uses a version of _stochastic weight averaging_ \[[9](#bib.bib9)\]. Every roughly 250,000 training samples, a snapshot of the weights is saved, and every four snapshots, a new candidate neural net is produced by taking an exponential moving average of snapshots with decay = 0.75 (averaging four snapshots of lookback). Candidate nets must pass a _gating_ test by winning at least 100 out of 200 test games against the current net to become the new net for self-play. See Appendix E for details.
In total, KataGo’s main run lasted for 19 days using a maximum of 28 V100 GPUs at any time (averaging 26-27) and generated about 241 million training samples across 4.2 million games. Self-play games used Tromp-Taylor rules \[[21](#bib.bib21)\] modified to not require capturing stones within pass-alive-territory44 4 In Go, a version of Benson’s algorithm \[[1](#bib.bib1)\] can prove areas safe even given unboundedly many consecutive opponent moves (“pass-alive”), enabling this minor optimization.. ‘‘Ko’’, ‘‘suicide’’, and ‘‘komi’’ rules also varied from Tromp-Taylor randomly, and some proportion of games were randomly played on smaller boards55 5 Almost all major AlphaZero reproductions in Go have been hardcoded to fixed board sizes and rules. Although not the focus of this paper, KataGo’s randomization allows training a _single_ model that generalizes across all these variations.. See Appendix D for other details.
## 3 Major General Improvements
### 3.1 Playout Cap Randomization
One of the major improvements in KataGo’s training process over AlphaZero is to randomly vary the number of playouts on different turns to relieve a major tension between policy and value training.
In the AlphaZero process, the game outcome value target is highly data-limited, with only one noisy binary result per entire game. Holding compute fixed, it would likely be beneficial for value training to use only a small number of playouts per turn to generate more games, even if those games are of slightly lower quality. For example, in the first version of AlphaGo, self-play using only a single playout per turn (i.e., directly using the policy) was still of sufficient quality to train a decent value net \[[16](#bib.bib16)\].
However, informal prior research by Forsten (2019) \[[6](#bib.bib6)\] has suggested that at least in Go, ideal numbers of playouts for policy learning are much larger, not far from AlphaZero’s choice of 800 playouts per move \[[17](#bib.bib17)\]. Although the policy gets many samples per game, unless the number of playouts is larger than ideal for value training, the search usually does not deviate much from the policy prior, so the policy does not readily improve.
We introduce _playout cap randomization_ to mitigate this tension. On a small proportion <math id="S3.SS1.p4.m1" alttext="p" display="inline" intent=":literal">
<semantics>
<mi>p</mi>
<annotation encoding="application/x-tex">p</annotation>
</semantics>
</math> of turns, we perform a full search, stopping when the tree reaches a cap of <math id="S3.SS1.p4.m2" alttext="N" display="inline" intent=":literal">
<semantics>
<mi>N</mi>
<annotation encoding="application/x-tex">N</annotation>
</semantics>
</math> nodes, and for all other turns we perform a fast search with a much smaller cap of <math id="S3.SS1.p4.m3" alttext="n&lt;N" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>n</mi>
<mo>&lt;</mo>
<mi>N</mi>
</mrow>
<annotation encoding="application/x-tex">n&lt;N</annotation>
</semantics>
</math>. Only turns with a full search are recorded for training. For fast searches, we also disable Dirichlet noise and other explorative settings, maximizing strength. For KataGo’s main 19-day run, we chose <math id="S3.SS1.p4.m4" alttext="p=0.25" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>p</mi>
<mo>=</mo>
<mn>0.25</mn>
</mrow>
<annotation encoding="application/x-tex">p=0.25</annotation>
</semantics>
</math> and <math id="S3.SS1.p4.m5" alttext="(N,n)=(600,100)" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mo stretchy="false">(</mo>
<mi>N</mi>
<mo>,</mo>
<mi>n</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo>=</mo>
<mrow>
<mo stretchy="false">(</mo>
<mn>600,100</mn>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">(N,n)=(600,100)</annotation>
</semantics>
</math> initially, annealing up to <math id="S3.SS1.p4.m6" alttext="(1000,200)" display="inline" intent=":literal">
<semantics>
<mrow>
<mo stretchy="false">(</mo>
<mn>1000,200</mn>
<mo stretchy="false">)</mo>
</mrow>
<annotation encoding="application/x-tex">(1000,200)</annotation>
</semantics>
</math> after the first two days of training.
Because most moves use a fast search, more games are played, improving value training. But since <math id="S3.SS1.p5.m1" alttext="n" display="inline" intent=":literal">
<semantics>
<mi>n</mi>
<annotation encoding="application/x-tex">n</annotation>
</semantics>
</math> is small, fast searches cost only a limited fraction of the computation time, so the drop in the number of good policy samples per computation time is not large. The ablation studies presented in section [5.2](#S5.SS2 "5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") indicate that playout cap randomization indeed outperforms a variety of fixed numbers of playouts.
### 3.2 Forced Playouts and Policy Target Pruning
Like AlphaZero and other implementations such as ELF and Leela Zero, KataGo uses the final root playout distribution from MCTS to produce the policy target for training. However, KataGo does _not_ use the raw distribution. Instead, we introduce _policy target pruning_, a new method which enables improved exploration via _forced playouts_.
We observed in informal tests that even if a Dirichlet noise move was good, its initial evaluation might be negative, preventing further search and leaving the move undiscovered. Therefore, for each child <math id="S3.SS2.p2.m1" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> of the root that has received any playouts, we ensure it receives a minimum number of _forced playouts_ based on the noised policy and the total sum of playouts so far:
<table id="S3.Ex4">
<tbody>
<tr>
<td>
</td>
<td>
<math id="S3.Ex4.m1" alttext="n_{\text{forced}}(c)=\left(kP(c)\sum_{c^{\prime}}N(c^{\prime})\right)^{1/2}" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<msub>
<mi>n</mi>
<mtext>forced</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<msup>
<mrow>
<mo>(</mo>
<mrow>
<mi>k</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mi>P</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<munder>
<mo movablelimits="false">∑</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
</munder>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</mrow>
<mo>)</mo>
</mrow>
<mrow>
<mn>1</mn>
<mo>/</mo>
<mn>2</mn>
</mrow>
</msup>
</mrow>
<annotation encoding="application/x-tex">n_{\text{forced}}(c)=\left(kP(c)\sum_{c^{\prime}}N(c^{\prime})\right)^{1/2}</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
We do this by setting the MCTS selection urgency <math id="S3.SS2.p2.m2" alttext="\text{PUCT}(c)" display="inline" intent=":literal">
<semantics>
<mrow>
<mtext>PUCT</mtext>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\text{PUCT}(c)</annotation>
</semantics>
</math> to infinity whenever a child of the root has fewer than this many playouts. The exponent of <math id="S3.SS2.p2.m3" alttext="1/2&lt;1" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mn>1</mn>
<mo>/</mo>
<mn>2</mn>
</mrow>
<mo>&lt;</mo>
<mn>1</mn>
</mrow>
<annotation encoding="application/x-tex">1/2&lt;1</annotation>
</semantics>
</math> ensures that forced playouts scale with search but asymptotically decay to a zero proportion for bad moves, and <math id="S3.SS2.p2.m4" alttext="k=2" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>k</mi>
<mo>=</mo>
<mn>2</mn>
</mrow>
<annotation encoding="application/x-tex">k=2</annotation>
</semantics>
</math> is large enough to actually force a small percent of playouts in practice.
However, the vast majority of the time, noise moves are bad moves, and in AlphaZero since the policy target is the playout distribution, we would train the policy to predict these extra bad playouts. Therefore, we perform a _policy target pruning_ step. In particular, we identify the child <math id="S3.SS2.p3.m1" alttext="c^{*}" display="inline" intent=":literal">
<semantics>
<msup>
<mi>c</mi>
<mo>∗</mo>
</msup>
<annotation encoding="application/x-tex">c^{*}</annotation>
</semantics>
</math> with the most playouts, and then from each other child <math id="S3.SS2.p3.m2" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math>, we subtract up to <math id="S3.SS2.p3.m3" alttext="n_{\text{forced}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>n</mi>
<mtext>forced</mtext>
</msub>
<annotation encoding="application/x-tex">n_{\text{forced}}</annotation>
</semantics>
</math> playouts so long as it does not cause <math id="S3.SS2.p3.m4" alttext="\text{PUCT}(c)&gt;=\text{PUCT}(c^{*})" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mtext>PUCT</mtext>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>&gt;=</mo>
<mrow>
<mtext>PUCT</mtext>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>∗</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\text{PUCT}(c)&gt;=\text{PUCT}(c^{*})</annotation>
</semantics>
</math>, holding constant the _final_ utility estimate for both. This subtracts all “extra” playouts that normal PUCT would not have chosen on its own, unless a move was found to be good. Additionally, we outright prune children that are reduced to a single playout. See Figure [1](#S3.F1 "Figure 1 ‣ 3.2 Forced Playouts and Policy Target Pruning ‣ 3 Major General Improvements ‣ Accelerating Self-Play Learning in Go") for a visualization of the effect on the learned policy.
 Refer to caption Refer to caption 
Figure 1: Log policy of 10-block nets, white to play. Left: trained with forced playouts and policy target pruning. Right: trained without. Dark/red through bright green ranges from about <math id="S3.F1.m3" alttext="p=\text{2e-4}" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>p</mi>
<mo>=</mo>
<mtext>2e-4</mtext>
</mrow>
<annotation encoding="application/x-tex">p=\text{2e-4}</annotation>
</semantics>
</math> to <math id="S3.F1.m4" alttext="p=1" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>p</mi>
<mo>=</mo>
<mn>1</mn>
</mrow>
<annotation encoding="application/x-tex">p=1</annotation>
</semantics>
</math>. Pruning reduces the policy mass on many bad moves near the edges.
The critical feature of such pruning is that it allows _decoupling the policy target in AlphaZero from the dynamics of MCTS or the use of explorative noise_. There is no reason to expect the optimal level of playout dispersion in MCTS to also be optimal for the policy target and the long-term convergence of the neural net. Our use of policy target pruning with forced playouts, though an improvement, is only a simple application of this method. We are eager to explore others in the future, including alterations to the PUCT formula itself66 6 The PUCT formula <math id="footnotex6.m1a" alttext="V(c)+c_{\text{PUCT}}P(c)\frac{\sqrt{\sum_{c^{\prime}}N(c^{\prime})}}{1+N(c)}" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>V</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>+</mo>
<mrow>
<msub>
<mi>c</mi>
<mtext>PUCT</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mi>P</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mfrac>
<msqrt>
<mrow>
<mstyle displaystyle="false">
<msub>
<mo maxsize="0.700em" minsize="0.700em" stretchy="true">∑</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
</msub>
</mstyle>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msup>
<mi>c</mi>
<mo>′</mo>
</msup>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</msqrt>
<mrow>
<mn>1</mn>
<mo>+</mo>
<mrow>
<mi>N</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</mfrac>
</mrow>
</mrow>
<annotation encoding="application/x-tex">V(c)+c_{\text{PUCT}}P(c)\frac{\sqrt{\sum_{c^{\prime}}N(c^{\prime})}}{1+N(c)}</annotation>
</semantics>
</math> has the property that if <math id="footnotex6.m2a" alttext="V" display="inline" intent=":literal">
<semantics>
<mi>V</mi>
<annotation encoding="application/x-tex">V</annotation>
</semantics>
</math> is constant, then playouts will be roughly proportional to <math id="footnotex6.m3a" alttext="P" display="inline" intent=":literal">
<semantics>
<mi>P</mi>
<annotation encoding="application/x-tex">P</annotation>
</semantics>
</math>. Informal tests suggest this is important to the convergence of <math id="footnotex6.m4a" alttext="P" display="inline" intent=":literal">
<semantics>
<mi>P</mi>
<annotation encoding="application/x-tex">P</annotation>
</semantics>
</math>, and without something like target pruning, alternate formulas can disrupt training even when improving match strength..
### 3.3 Global Pooling
Another improvement in KataGo over earlier work is from adding _global pooling_ layers at various points in the neural network. This enables the convolutional layers to condition on global context, which would be hard or impossible with the limited perceptual radius of convolution alone.
In KataGo, given a set of <math id="S3.SS3.p2.m1" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> channels, a _global pooling layer_ computes (1) the mean of each channel, (2) the mean of each channel scaled linearly with the width of the board, and (3) the maximum of each channel. This produces a total of <math id="S3.SS3.p2.m2" alttext="3c" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>3</mn>
<mo lspace="0em" rspace="0em">​</mo>
<mi>c</mi>
</mrow>
<annotation encoding="application/x-tex">3c</annotation>
</semantics>
</math> output values. These layers are used in a _global pooling bias structure_ consisting of:
*   •
    Input tensors <math id="S3.I1.i1.p1.m1" alttext="X" display="inline" intent=":literal">
    <semantics>
    <mi>X</mi>
    <annotation encoding="application/x-tex">X</annotation>
    </semantics>
    </math> (shape <math id="S3.I1.i1.p1.m2" alttext="b\times b\times c_{X}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{X}</annotation>
    </semantics>
    </math>) and <math id="S3.I1.i1.p1.m3" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math> (shape <math id="S3.I1.i1.p1.m4" alttext="b\times b\times c_{G}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>G</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{G}</annotation>
    </semantics>
    </math>).
*   •
    A batch normalization layer and ReLu activation applied to <math id="S3.I1.i2.p1.m1" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math> (output shape <math id="S3.I1.i2.p1.m2" alttext="b\times b\times c_{G}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>G</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{G}</annotation>
    </semantics>
    </math>).
*   •
    A global pooling layer (output shape <math id="S3.I1.i3.p1.m1" alttext="3c_{G}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>3</mn>
    <mo lspace="0em" rspace="0em">​</mo>
    <msub>
    <mi>c</mi>
    <mi>G</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">3c_{G}</annotation>
    </semantics>
    </math>).
*   •
    A fully connected layer to <math id="S3.I1.i4.p1.m1" alttext="c_{X}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    <annotation encoding="application/x-tex">c_{X}</annotation>
    </semantics>
    </math> outputs (output shape <math id="S3.I1.i4.p1.m2" alttext="c_{X}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    <annotation encoding="application/x-tex">c_{X}</annotation>
    </semantics>
    </math>).
*   •
    Channelwise addition with <math id="S3.I1.i5.p1.m1" alttext="X" display="inline" intent=":literal">
    <semantics>
    <mi>X</mi>
    <annotation encoding="application/x-tex">X</annotation>
    </semantics>
    </math> (output shape <math id="S3.I1.i5.p1.m2" alttext="b\times b\times c_{X}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{X}</annotation>
    </semantics>
    </math>).
Refer to caption
Figure 2: Global pooling bias structure, globally aggregating values of one set of channels to bias another set of channels.
See Figure [2](#S3.F2 "Figure 2 ‣ 3.3 Global Pooling ‣ 3 Major General Improvements ‣ Accelerating Self-Play Learning in Go") for a diagram. This structure follows the first convolution layer of two to three of the residual blocks in KataGo’s neural nets, and the first convolution layer in the policy head. It is also used in the value head with a slight further modification. See Appendix A for details.
In Section [5.2](#S5.SS2 "5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") our experiments show that this greatly improves the later stages of training. As Go contains explicit nonlocal tactics (“ko”), this is not surprising. But global context should help even in domains without explicit nonlocal interactions. For example, in a wide variety of strategy games, strong players, when winning, alter their local move preferences to favor “simple” options, whereas when losing they seek “complication”. Global pooling allows convolutional nets to internally condition on such global context.
The general idea of using global context is by no means novel to our work. For example, Hu et al. (2018) have introduced a “Squeeze-and-Excitation” architecture to achieve new results in image classification \[[8](#bib.bib8)\]. Although their implementation is different, the fundamental concept is the same. And though not formally published, Squeeze-Excite-like architectures are now in use in some online AlphaZero-related projects \[[10](#bib.bib10), [11](#bib.bib11)\], and we look forward to exploring it ourselves in future research.
### 3.4 Auxiliary Policy Targets
As another generalizable improvement over AlphaZero, we add an auxiliary policy target that predicts the opponent’s reply on the following turn to improve regularization. This idea is not entirely new, having been found by Tian and Zhu in Facebook’s bot Darkforest to improve supervised move prediction \[[20](#bib.bib20)\], but as far as we know, KataGo is the first to apply it to the AlphaZero process.
We simply have the policy head output a new channel predicting this target, adding a term to the loss function:
<table id="S3.Ex5">
<tbody>
<tr>
<td>
</td>
<td>
<math id="S3.Ex5.m1" alttext="-w_{\text{opp}}\sum_{m\in\text{moves}}\pi_{\text{opp}}(m)\log(\hat{\pi}_{\text{opp}}(m))" display="block" intent=":literal">
<semantics>
<mrow>
<mo>−</mo>
<msub>
<mi>w</mi>
<mtext>opp</mtext>
</msub>
<munder>
<mo movablelimits="false">∑</mo>
<mrow>
<mi>m</mi>
<mo>∈</mo>
<mtext>moves</mtext>
</mrow>
</munder>
<msub>
<mi>π</mi>
<mtext>opp</mtext>
</msub>
<mrow>
<mo stretchy="false">(</mo>
<mi>m</mi>
<mo rspace="0.167em" stretchy="false">)</mo>
</mrow>
<mi>log</mi>
<mrow>
<mo stretchy="false">(</mo>
<msub>
<mover accent="true">
<mi>π</mi>
<mo>^</mo>
</mover>
<mtext>opp</mtext>
</msub>
<mrow>
<mo stretchy="false">(</mo>
<mi>m</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">-w_{\text{opp}}\sum_{m\in\text{moves}}\pi_{\text{opp}}(m)\log(\hat{\pi}_{\text{opp}}(m))</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="S3.SS4.p2.m1" alttext="\pi_{\text{opp}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>π</mi>
<mtext>opp</mtext>
</msub>
<annotation encoding="application/x-tex">\pi_{\text{opp}}</annotation>
</semantics>
</math> is the policy target that will be recorded for the turn _after_ the current turn, <math id="S3.SS4.p2.m2" alttext="\hat{\pi}_{\text{opp}}" display="inline" intent=":literal">
<semantics>
<msub>
<mover accent="true">
<mi>π</mi>
<mo>^</mo>
</mover>
<mtext>opp</mtext>
</msub>
<annotation encoding="application/x-tex">\hat{\pi}_{\text{opp}}</annotation>
</semantics>
</math> is the neural net’s prediction of <math id="S3.SS4.p2.m3" alttext="\pi_{\text{opp}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>π</mi>
<mtext>opp</mtext>
</msub>
<annotation encoding="application/x-tex">\pi_{\text{opp}}</annotation>
</semantics>
</math>, and <math id="S3.SS4.p2.m4" alttext="w_{\text{opp}}=0.15" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>w</mi>
<mtext>opp</mtext>
</msub>
<mo>=</mo>
<mn>0.15</mn>
</mrow>
<annotation encoding="application/x-tex">w_{\text{opp}}=0.15</annotation>
</semantics>
</math> weights this target only a fraction as much as the actual policy, since it is for regularization only and is never actually used for play.
We find in Section [5.2](#S5.SS2 "5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") that this produces a modest but clear benefit. Moreover, this idea could apply to a wide range of reinforcement-learning tasks. Even in single-agent situations, one could predict one’s own future actions, or predict the environment (treating the environment as an “agent”). Along with Section [4.1](#S4.SS1 "4.1 Auxiliary Ownership and Score Targets ‣ 4 Major Domain-Specific Improvements ‣ Accelerating Self-Play Learning in Go"), it shows how enriching the training data with additional targets is valuable when data is limited or expensive. We believe it deserves attention as a simple and nearly costless method to regularize the AlphaZero process or other broader learning algorithms.
## 4 Major Domain-Specific Improvements
### 4.1 Auxiliary Ownership and Score Targets
One of the major improvements in KataGo’s training process over AlphaZero comes from adding auxiliary ownership and score prediction targets. Similar targets were earlier explored in work by Wu et al. (2018) \[[22](#bib.bib22)\] in supervised learning, where the authors found improved mean squared error on human game result prediction and mildly improved the strength of their overall bot, CGI.
To our knowledge, KataGo is the first to publicly apply such ideas to the reinforcement-learning-like context of self-play training in Go77 7 A bot “Golaxy” developed by a Chinese research group appears also capable of making score predictions, but we are not currently aware of anywhere they have published their methods.. While the targets themselves are game-specific, they also highlight a more general heuristic underemphasized in transfer- and multi-task-learning literature.
As observed earlier, in AlphaZero, learning is highly constrained by data and noise on the game outcome prediction. But although the game outcome is noisy and binary, it is a direct function of finer variables: the final score difference and the ownership of each board location88 8 In Go, every point occupied or surrounded at the end of the game scores 1 point. The second player also receives a _komi_ of typically 7.5 points. The player with more points wins.. Decomposing the game result into these finer variables and predicting them as well should improve regularization.
Therefore, we add these outputs and three additional terms to the loss function:
*   •
    Ownership loss:
    <table id="S4.Ex6">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="S4.Ex6.m1" alttext="-w_{o}\sum_{l\in\text{board}}\sum_{p\in\text{players}}o(l,p)\log\left(\hat{o}(l,p)\right)" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <msub>
    <mi>w</mi>
    <mi>o</mi>
    </msub>
    <munder>
    <mo movablelimits="false" rspace="0em">∑</mo>
    <mrow>
    <mi>l</mi>
    <mo>∈</mo>
    <mtext>board</mtext>
    </mrow>
    </munder>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>p</mi>
    <mo>∈</mo>
    <mtext>players</mtext>
    </mrow>
    </munder>
    <mi>o</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo>(</mo>
    <mover accent="true">
    <mi>o</mi>
    <mo>^</mo>
    </mover>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo>)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{o}\sum_{l\in\text{board}}\sum_{p\in\text{players}}o(l,p)\log\left(\hat{o}(l,p)\right)</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="S4.I1.i1.p1.m1" alttext="o(l,p)\in\{0,0.5,1\}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mrow>
    <mi>o</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">{</mo>
    <mrow>
    <mn>0</mn>
    <mo>,</mo>
    <mn>0.5</mn>
    <mo>,</mo>
    <mn>1</mn>
    </mrow>
    <mo stretchy="false">}</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">o(l,p)\in\{0,0.5,1\}</annotation>
    </semantics>
    </math> indicates if <math id="S4.I1.i1.p1.m2" alttext="l" display="inline" intent=":literal">
    <semantics>
    <mi>l</mi>
    <annotation encoding="application/x-tex">l</annotation>
    </semantics>
    </math> is finally owned by <math id="S4.I1.i1.p1.m3" alttext="p" display="inline" intent=":literal">
    <semantics>
    <mi>p</mi>
    <annotation encoding="application/x-tex">p</annotation>
    </semantics>
    </math>, or is shared, <math id="S4.I1.i1.p1.m4" alttext="\hat{o}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>o</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{o}</annotation>
    </semantics>
    </math> is the prediction of <math id="S4.I1.i1.p1.m5" alttext="o" display="inline" intent=":literal">
    <semantics>
    <mi>o</mi>
    <annotation encoding="application/x-tex">o</annotation>
    </semantics>
    </math>, and <math id="S4.I1.i1.p1.m6" alttext="w_{o}=1.5/b^{2}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mi>o</mi>
    </msub>
    <mo>=</mo>
    <mrow>
    <mn>1.5</mn>
    <mo>/</mo>
    <msup>
    <mi>b</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">w_{o}=1.5/b^{2}</annotation>
    </semantics>
    </math> where <math id="S4.I1.i1.p1.m7" alttext="b\in[9,19]" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">[</mo>
    <mrow>
    <mn>9</mn>
    <mo>,</mo>
    <mn>19</mn>
    </mrow>
    <mo stretchy="false">]</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">b\in[9,19]</annotation>
    </semantics>
    </math> is the board width.
*   •
    Score belief loss (“pdf”):
    <table id="S4.Ex7">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="S4.Ex7.m1" alttext="-w_{\text{spdf}}\sum_{x\in\text{possible scores}}p_{s}(x)\log(\hat{p}_{s}(x))" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <msub>
    <mi>w</mi>
    <mtext>spdf</mtext>
    </msub>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>x</mi>
    <mo>∈</mo>
    <mtext>possible scores</mtext>
    </mrow>
    </munder>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{\text{spdf}}\sum_{x\in\text{possible scores}}p_{s}(x)\log(\hat{p}_{s}(x))</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="S4.I1.i2.p1.m1" alttext="p_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">p_{s}</annotation>
    </semantics>
    </math> is a one-hot encoding of the final score difference, <math id="S4.I1.i2.p1.m2" alttext="\hat{p}_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">\hat{p}_{s}</annotation>
    </semantics>
    </math> is the prediction of <math id="S4.I1.i2.p1.m3" alttext="p_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">p_{s}</annotation>
    </semantics>
    </math>, and <math id="S4.I1.i2.p1.m4" alttext="w_{\text{spdf}}=0.02" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>spdf</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.02</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{spdf}}=0.02</annotation>
    </semantics>
    </math>.
*   •
    Score belief loss (“cdf”):
    <table id="S4.Ex8">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="S4.Ex8.m1" alttext="w_{\text{scdf}}\sum_{x\in\text{possible scores}}\left(\sum_{y&lt;x}p_{s}(y)-\hat{p}_{s}(y)\right)^{2}" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scdf</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <munder>
    <mo movablelimits="false" rspace="0em">∑</mo>
    <mrow>
    <mi>x</mi>
    <mo>∈</mo>
    <mtext>possible scores</mtext>
    </mrow>
    </munder>
    <msup>
    <mrow>
    <mo>(</mo>
    <mrow>
    <mrow>
    <munder>
    <mo lspace="0em" movablelimits="false">∑</mo>
    <mrow>
    <mi>y</mi>
    <mo>&lt;</mo>
    <mi>x</mi>
    </mrow>
    </munder>
    <mrow>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>y</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <mo>−</mo>
    <mrow>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>y</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <mo>)</mo>
    </mrow>
    <mn>2</mn>
    </msup>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scdf}}\sum_{x\in\text{possible scores}}\left(\sum_{y&lt;x}p_{s}(y)-\hat{p}_{s}(y)\right)^{2}</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="S4.I1.i3.p1.m1" alttext="w_{\text{scdf}}=0.02" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scdf</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.02</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scdf}}=0.02</annotation>
    </semantics>
    </math>. While the “pdf” loss rewards guessing the score exactly, this “cdf” loss pushes the overall mass to be near the final score.
We show in our ablation runs in Section [5.2](#S5.SS2 "5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") that these auxiliary targets noticeably improve the efficiency of learning. This holds even up through the ends of those runs (though shorter, the runs still reach a strength similar to human-professional), well beyond where the neural net must have already developed a sophisticated judgment of the board.
It might be surprising that these targets would continue to help beyond the earliest stages. We offer an intuition: consider the task of updating from a game primarily lost due to misjudging a particular region of the board. With only a final binary result, the neural net can only “guess” at what aspect of the board position caused the loss. By contrast, with an ownership target, the neural net receives direct feedback on which area of the board was mispredicted, with large errors and gradients localized to the mispredicted area. The neural net should therefore require fewer samples to perform the correct credit assignment and update correctly.
As with auxiliary policy targets, these results are consistent with work in transfer and multi-task learning showing that adding targets or tasks can improve performance. But the literature is scarcer in theory on _when_ additional targets may help – see Zhang and Yang (2017) \[[23](#bib.bib23)\] for discussion as well as Bingel and Søgaard (2017) \[[2](#bib.bib2)\] for a study in NLP domains. Our results suggest a heuristic: _whenever a desired target can be expressed as a sum, conjunction, or disjunction of separate subevents, or would be highly correlated with such subevents, predicting those subevents is likely to help_. This is because such a relation should allow for a specific mechanism: that gradients from a mispredicted sub-event will provide sharper, more localized feedback than from the overall event, improving credit assignment.
Refer to caption
Figure 3: Visualization of ownership predictions by the trained neural net.
We are likely not the first to discover such a heuristic. And of course, it may not always be applicable. But we feel it is worth highlighting both for practical use and as an avenue for further research, because when applicable, it is a potential path to study and improve the reliability of multi-task-learning approaches for more general problems.
### 4.2 Game-specific Features
In addition to raw features indicating the stones on the board, the history, and the rules and komi in effect, KataGo includes a few game-specific higher-level features in the input to its neural net, similar to those in earlier work \[[4](#bib.bib4), [3](#bib.bib3), [12](#bib.bib12)\]. These features are liberties, komi parity, pass-alive regions, and features indicating ladders (a particular kind of capture tactic). See Appendix A for details.
Additionally, KataGo uses two minor Go-specific optimizations, where after a certain number of consecutive passes, moves in pass-alive territory are prohibited, and where a tiny bias is added to favor passing when passing and continuing play would lead to identical scores. Both optimizations slightly speed up the end of the game.
To measure the effect of these game-specific features and optimizations, we include in Section [5.2](#S5.SS2 "5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") an ablation run that disables both ending optimizations and all input features other than the locations of stones, previous move history, and game rules. We find they contribute noticeably to the learning speed, but account for only a small fraction of the total improvement in KataGo.
## 5 Results
### 5.1 Testing Versus ELF and Leela Zero
We tested KataGo against ELF and Leela Zero 0.17 using their publicly-available source code and trained networks.
We sampled roughly every fifth Leela Zero neural net over its training history from “LZ30” through “LZ225”, the last several networks well exceeding even ELF’s strength. Between every pair of Leela Zero nets fewer than 35 versions apart, we played about 45 games to establish approximate relative strengths of the Leela Zero nets as a benchmark.
We also sampled KataGo over its training history, for each version playing batches of games versus random Leela Zero nets with frequency proportional to the predicted variance <math id="S5.SS1.p3.m1" alttext="p(1-p)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>p</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mn>1</mn>
<mo>−</mo>
<mi>p</mi>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">p(1-p)</annotation>
</semantics>
</math> of the game result. The winning chance <math id="S5.SS1.p3.m2" alttext="p" display="inline" intent=":literal">
<semantics>
<mi>p</mi>
<annotation encoding="application/x-tex">p</annotation>
</semantics>
</math> was continuously estimated from the global Bayesian maximum-likelihood Elo based on all game results so far99 9 Using a custom implementation of BayesElo \[[5](#bib.bib5)\].. This ensured that games would be varied yet informative. We also ran ELF’s final ‘‘V2’’ neural network using Leela Zero’s engine1010 10 ELF and Leela Zero neural nets are inter-compatible., with ELF playing against both Leela Zero and KataGo using the same opponent sampling.
Games used a 19x19 board with a fixed 7.5 komi under Tromp-Taylor rules, with a fixed 1600 visits, resignation below 2% winrate, and multithreading disabled. To encourage opening variety, both bots randomized with a temperature of 0.2 in the first 20 turns. Both also used a “lower-confidence-bound” move selection method to improve match strength \[[15](#bib.bib15)\]. Final Elo ratings were based on the final set of about 21000 games.
Refer to caption
Figure 4: 1600-visit Elo progression of KataGo (blue, leftmost) vs. Leela Zero (red, center) and ELF (green diamond). X-axis: self-play cost in billions of equivalent 20 block x 256 channel queries. Note the log-scale. Leela Zero’s costs are highly approximate.
To compare the efficiency of training, we computed a crude indicative metric of total self-play computation by modeling a neural net with <math id="S5.SS1.p5.m1" alttext="b" display="inline" intent=":literal">
<semantics>
<mi>b</mi>
<annotation encoding="application/x-tex">b</annotation>
</semantics>
</math> blocks and <math id="S5.SS1.p5.m2" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> channels as having cost <math id="S5.SS1.p5.m3" alttext="\sim bc^{2}" display="inline" intent=":literal">
<semantics>
<mrow>
<mphantom>
</mphantom>
<mo>∼</mo>
<mrow>
<mi>b</mi>
<mo lspace="0em" rspace="0em">​</mo>
<msup>
<mi>c</mi>
<mn>2</mn>
</msup>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\sim bc^{2}</annotation>
</semantics>
</math> per query1111 11 This metric was chosen in part as a very rough way to normalize out hardware and engineering differences. For KataGo, we also conservatively computed costs under this metric as if all queries were on the full 19x19 board.. For KataGo we just counted self-play queries for each size and multiplied. For ELF, we approximated queries by sampling the average game length from its public training data and multiplied by ELF’s 1600 playouts per move, discounting by 20% to roughly account for transposition caching. For Leela Zero we estimated it similarly, also interpolating costs where data was missing1212 12 Due to online hosting issues, some Leela Zero training data is no longer publicly available.. Leela Zero also generated data using ELF’s prototype networks, but we did _not_ attempt to estimate this cost1313 13 At various points, Leela Zero also used data from stronger ELF OpenGo nets, likely causing it to learn faster than it would unaided. We did _not_ attempt to count the cost of this additional data..
KataGo compares highly favorably with both ELF and Leela Zero. Shown in Figure [4](#S5.F4 "Figure 4 ‣ 5.1 Testing Versus ELF and Leela Zero ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") is a plot of Elo ratings versus estimated compute for all three. KataGo outperforms ELF in learning efficiency under this metric by about a factor of 50. Leela Zero appears to outperform ELF as well, but the Elo ratings would be expected to unfairly favor Leela since its final network size is 40 blocks, double that of ELF, and the ratings are based on equal search nodes rather than GPU cost. Additionally, Leela Zero’s training occurred over multiple years rather than ELF’s two weeks, reducing latency and parallelization overhead. Yet KataGo still outperforms Leela Zero by a factor of 10 despite the same network size as ELF and a similarly short training time. Early on, the improvement factor appears larger, but partly this is because the first 10%-15% of Leela Zero’s run contained some bugs that slowed learning.
We also ran three 400-game matches on a single V100 GPU against ELF using ELF’s native engine. In the first, both sides used 1600 playouts/move with no batching. In the second, KataGo used 9s/move (16 threads, max batch size 16) and ELF used 16,000 playouts/move (batch size 16), which ELF performs in 9 seconds. In the third, we doubled ELF’s batch size, improving its nominal speed to 7.5s/move, and lowered KataGo to 7.5s/move. As summarized in Table [1](#S5.T1 "Table 1 ‣ 5.1 Testing Versus ELF and Leela Zero ‣ 5 Results ‣ Accelerating Self-Play Learning in Go"), in all three matches KataGo defeated ELF, confirming its strength level at both low and high playouts and at both fixed search and fixed wall clock time settings.
Table 1: KataGo match results versus ELF, with the implied Elo difference (plus or minus two std. deviations of confidence).
### 5.2 Ablation Runs
To study the impact of the techniques presented in this paper, we ran shorter training runs with various components removed. These ablation runs went for about 2 days each, with identical parameters except for the following differences:
*   •
    FixedN - Replaces playout cap randomization with a fixed cap <math id="S5.I1.i1.p1.m1" alttext="N\in\{100,150,200,250,600\}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>N</mi>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">{</mo>
    <mn>100,150,200,250,600</mn>
    <mo stretchy="false">}</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">N\in\{100,150,200,250,600\}</annotation>
    </semantics>
    </math>. For <math id="S5.I1.i1.p1.m2" alttext="N=600" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>N</mi>
    <mo>=</mo>
    <mn>600</mn>
    </mrow>
    <annotation encoding="application/x-tex">N=600</annotation>
    </semantics>
    </math> the window size was also doubled, as an informal test without doubling showed major overfitting due to lack of data.
*   •
    NoForcedTP - Removes forced playouts and policy target pruning.
*   •
    NoGPool - Removes global pooling from residual blocks and the policy head except for computing the “pass” output.
*   •
    NoPAux - Removes the auxiliary policy target.
*   •
    NoVAux - Removes the ownership and score targets.
*   •
    NoGoFeat - Removes all game-specific higher-level input features and the minor optimizations involving passing listed in Section [4.2](#S4.SS2 "4.2 Game-specific Features ‣ 4 Major Domain-Specific Improvements ‣ Accelerating Self-Play Learning in Go").
We sampled neural nets from these runs together with KataGo’s main run, and evaluated them the same way as when testing against Leela Zero and ELF: playing 19x19 games between random versions based on the predicted variance <math id="S5.SS2.p2.m1" alttext="p(1-p)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>p</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mn>1</mn>
<mo>−</mo>
<mi>p</mi>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">p(1-p)</annotation>
</semantics>
</math> of the result. Final Elos are based on the final set of about 147,000 games (note that these Elos are not directly comparable to those in Section [5.1](#S5.SS1 "5.1 Testing Versus ELF and Leela Zero ‣ 5 Results ‣ Accelerating Self-Play Learning in Go")).
Refer to caption
Figure 5: KataGo’s main run versus Fixed runs. X-axis is the cumulative self-play cost in millions of equivalent 20 block x 256 channel queries.
Refer to caption
Figure 6: KataGo’s main run versus NoGPool, NoForcedTP, NoPAux. X-axis is the cumulative self-play cost in millions of equivalent 20 block x 256 channel queries.
Refer to caption
Figure 7: KataGo’s main run versus NoVAux, NoGoFeat. X-axis is the cumulative self-play cost in millions of equivalent 20 block x 256 channel queries.
As shown in Figure [5](#S5.F5 "Figure 5 ‣ 5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go"), playout cap randomization clearly outperforms a wide variety of possible fixed values of playouts. This is precisely what one would expect if the technique relieves the tension between the value and policy targets present for any fixed number of playouts. Interestingly, the 600-playout run showed a large jump in strength when increasing neural net size. We suspect this is due to poor convergence from early overfitting not entirely mitigated by doubling the training window.
As shown in Figure [6](#S5.F6 "Figure 6 ‣ 5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go"), global pooling noticeably improved learning efficiency, and forced playouts with policy target pruning and auxiliary policy targets also provided smaller but clear gains. Interestingly, all three showed little effect early on compared to later in the run. We suspect their relative value continues to increase beyond the two-day mark at which we stopped the ablation runs. These plots suggest that the total value of these general enhancements to self-play learning, along with playout cap randomization, is large.
As shown in Figure [7](#S5.F7 "Figure 7 ‣ 5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go"), removing auxiliary ownership and score targets resulted in a noticeable drop in learning efficiency. These results confirm the value of these auxiliary targets and the value, at least in Go, of regularization by predicting subcomponents of targets. Also, we observe a drop in efficiency from removing Go-specific input features and optimizations, demonstrating that there is still significant value in such domain-specific methods, but also accounting for only a part of the total speedup achieved by KataGo.
See Table [2](#S5.T2 "Table 2 ‣ 5.2 Ablation Runs ‣ 5 Results ‣ Accelerating Self-Play Learning in Go") for a summary. The product of the acceleration factors shown is approximately 9.1x. We suspect this is an underestimate of the true speedup since several techniques continued to increase in effectiveness as their runs progressed and the ablation runs were shorter than our full run. Some remaining differences with ELF and/or AlphaZero are likely due to infrastructure and implementation. Unfortunately, it was beyond our resources to replicate ELF and/or AlphaZero’s infrastructure of thousands of GPUs/TPUs for a precise comparison, or to run more extensive ablation runs each for as long as would be ideal.
Table 2: For each technique, the Elo of the ablation run omitting it as of reaching 2.5G equivalent 20b x 256c self-play queries (<math id="S5.T2.m2" alttext="\approx" display="inline" intent=":literal">
<semantics>
<mo>≈</mo>
<annotation encoding="application/x-tex">\approx</annotation>
</semantics>
</math> 2 days), and the factor increase in training time to reach that Elo. Factors are _approximate_ and are based on shorter runs.
## 6 Conclusions And Future Work
Still beginning only from random play with no external data, our bot KataGo achieves a level competitive with some of the top AlphaZero replications, but with an enormously greater efficiency than all such earlier work. In this paper, we presented a variety of techniques we used to improve self-play learning, many of which could be readily applied to other games or to problems in reinforcement learning more generally. Furthermore, our domain-specific improvements demonstrate a remaining gap between basic AlphaZero-like training and what could be possible, while also suggesting principles and possible avenues for improvement in general methods. We hope our work lays a foundation for further improvements in the data efficiency of reinforcement learning.
## References
*   \[1\] David Benson. Life in the game of go. Information Sciences, 10:17–29, 1976.
*   \[2\] Joachim Bingel and Anders Søgaard. Identifying beneficial task relations for multi-task learning in deep neural networks. In European Chapter of the Association for Computational Linguistics, 2017.
*   \[3\] Tristan Cazenave. Residual networks for computer go. IEEE Transactions on Games, 10(1):107–110, 2017.
*   \[4\] Christopher Clark and Amos Storkey. Training deep convolutional neural networks to play go. In 32nd International Conference on Machine Learning, page 1766–1774, 2015.
*   \[5\] Remi Coulom. Bayesian elo rating, 2010. https://www.remi-coulom.fr/Bayesian-Elo/.
*   \[6\] Henrik Forsten. Optimal amount of visits per move, 2019. Leela Zero project issue, https://github.com/leela-zero/leela-zero/issues/1416.
*   \[7\] Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Identity mappings in deep residual networks. In European Conference on Computer Vision, page 630–645. Springer, 2016.
*   \[8\] Jie Hu, Li Shen, Samuel Albanie, Gang Sun, and Enhua Wu. Squeeze-and-excitation networks. In IEEE Conference on Computer Vision and Pattern Recognition, pages 7132–7141, 2018.
*   \[9\] Pavel Izmailov, Dmitrii Podoprikhin, Timur Garipov, Dmitry Vetrov, and Andrew Gordon Wilson. Averaging weights leads to wider optima and better generalization. In Conference on Uncertainty in Artificial Intelligence, 2018.
*   \[10\] Gary Linscott et al., 2019. Leela Chess Zero project main webpage, https://lczero.org/.
*   \[11\] Tom Madams, Andrew Jackson, et al., 2019. MiniGo project main GitHub page, https://github.com/tensorflow/minigo/.
*   \[12\] Chris Maddison, Aja Huang, Ilya Sutskever, and David Silver. Move evaluation in go using deep convolutional neural networks. In International Conference on Learning Representations, 2015.
*   \[13\] Francesco Morandin, Gianluca Amato, Marco Fantozzi, Rosa Gini, Carlo Metta, and Maurizio Parton. Sai: a sensible artificial intelligence that plays with handicap and targets high scores in 9x9 go (extended version), 2019. arXiv preprint, arXiv:1905.10863.
*   \[14\] Gian-Carlo Pascutto et al., 2019. Leela Zero project main webpage, https://zero.sjeng.org/.
*   \[15\] Jonathan Roy. Fresh max\_lcb\_root experiments, 2019. Leela Zero project issue, https://github.com/leela-zero/leela-zero/issues/2282.
*   \[16\] David Silver, Aja Huang, Chris J. Maddison, Arthur Guez, Laurent Sifre, George van den Driessche, Julian Schrittwieser, Ioannis Antonoglou, Veda Panneershelvam, Marc Lanctot, et al. Mastering the game of go with deep neural networks and tree search. Nature, 529:484–489, 2016.
*   \[17\] David Silver, Thomas Hubert, Julian Schrittwieser, Ioannis Antonoglou, Matthew Lai, Arthur Guez, Marc Lanctot, Laurent Sifre, Dharshan Kumaran, Thore Graepel, et al. A general reinforcement learning algorithm that masters chess, shogi, and go through selfplay. Science, 362(6419):1140–1144, 2018.
*   \[18\] David Silver, Julian Schrittwieser, Karen Simonyan, Ioannis Antonoglou, Aja Huang, Arthur Guez, Thomas Hubert, Lucas Baker, Matthew Lai, Adrian Bolton, et al. Mastering the game of go without human knowledge. Nature, 550:354–359, 2017.
*   \[19\] Yuandong Tian, Jerry Ma, Qucheng Gong, Shubho Sengupta, Zhuoyuan Chen, James Pinkerton, and C. Lawrence Zitnick. Elf opengo: An analysis and open reimplementation of alphazero. In Thirty-Sixth International Conference on Machine Learning, 2019.
*   \[20\] Yuandong Tian and Yan Zhu. Better computer go player with neural network and long-term prediction. In International Conference on Learning Representations, 2016.
*   \[21\] John Tromp. The game of go, 2014. http://tromp.github.io/go.html.
*   \[22\] Ti-Rong Wu, I-Chen Wu, Guan-Wun Chen, Ting han Wei, Tung-Yi Lai, Hung-Chun Wu, and Li-Cheng Lan. Multi-labelled value networks for computer go. IEEE Transactions on Games, 10(4):378–389, 2018.
*   \[23\] Yu Zhang and Qiang Yang. A survey on multi-task learning, 2017. arXiv preprint, arXiv:1707.08114.
## Appendix A Neural Net Inputs and Architecture
The following is a detailed breakdown of KataGo’s neural net inputs and architecture. The neural net has two input tensors, which feed into a _trunk_ of residual blocks. Attached to the end of the trunk are a _policy head_ and a _value head_, each with several outputs and subcomponents.
### A.1 Inputs
The input to the neural net consists of two tensors, a <math id="A1.SS1.p1.m1" alttext="b\times b\times 18" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<mn>18</mn>
</mrow>
<annotation encoding="application/x-tex">b\times b\times 18</annotation>
</semantics>
</math> tensor of <math id="A1.SS1.p1.m2" alttext="18" display="inline" intent=":literal">
<semantics>
<mn>18</mn>
<annotation encoding="application/x-tex">18</annotation>
</semantics>
</math> binary features for each board location where where <math id="A1.SS1.p1.m3" alttext="b\in[b_{\text{min}},b_{\text{max}}]=[9,19]" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo>∈</mo>
<mrow>
<mo stretchy="false">[</mo>
<mrow>
<msub>
<mi>b</mi>
<mtext>min</mtext>
</msub>
<mo>,</mo>
<msub>
<mi>b</mi>
<mtext>max</mtext>
</msub>
</mrow>
<mo stretchy="false">]</mo>
</mrow>
<mo>=</mo>
<mrow>
<mo stretchy="false">[</mo>
<mrow>
<mn>9</mn>
<mo>,</mo>
<mn>19</mn>
</mrow>
<mo stretchy="false">]</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">b\in[b_{\text{min}},b_{\text{max}}]=[9,19]</annotation>
</semantics>
</math> is the width of the board, and a vector with <math id="A1.SS1.p1.m4" alttext="10" display="inline" intent=":literal">
<semantics>
<mn>10</mn>
<annotation encoding="application/x-tex">10</annotation>
</semantics>
</math> real values indicating overall properties of the game state. These features are summarized in Tables [3](#A1.T3 "Table 3 ‣ A.1 Inputs ‣ Appendix A Neural Net Inputs and Architecture ‣ Accelerating Self-Play Learning in Go") and [4](#A1.T4 "Table 4 ‣ A.1 Inputs ‣ Appendix A Neural Net Inputs and Architecture ‣ Accelerating Self-Play Learning in Go")
Table 3: Binary spatial-varying input features to the neural net. A “ladder” occurs when stones are forcibly capturable via consecutive inescapable atari (i.e. repeated capture threat).
Table 4: Overall game state input features to the neural net.
### A.2 Global Pooling
Certain layers in the neural net are _global pooling layers_. Given a set of <math id="A1.SS2.p1.m1" alttext="c" display="inline" intent=":literal">
<semantics>
<mi>c</mi>
<annotation encoding="application/x-tex">c</annotation>
</semantics>
</math> channels, a _global pooling layer_ computes:
1.  1.
    The mean of each channel
2.  2.
    The mean of each channel multiplied by <math id="A1.I1.i2.p1.m1" alttext="\frac{1}{10}(b-b_{\text{avg}})" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mfrac>
    <mn>1</mn>
    <mn>10</mn>
    </mfrac>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <mi>b</mi>
    <mo>−</mo>
    <msub>
    <mi>b</mi>
    <mtext>avg</mtext>
    </msub>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">\frac{1}{10}(b-b_{\text{avg}})</annotation>
    </semantics>
    </math>
3.  3.
    The maximum of each channel.
where <math id="A1.SS2.p1.m2" alttext="b_{\text{avg}}=0.5(b_{\text{min}}+b_{\text{max}})=0.5(9+19)" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>b</mi>
<mtext>avg</mtext>
</msub>
<mo>=</mo>
<mrow>
<mn>0.5</mn>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<msub>
<mi>b</mi>
<mtext>min</mtext>
</msub>
<mo>+</mo>
<msub>
<mi>b</mi>
<mtext>max</mtext>
</msub>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mn>0.5</mn>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mn>9</mn>
<mo>+</mo>
<mn>19</mn>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">b_{\text{avg}}=0.5(b_{\text{min}}+b_{\text{max}})=0.5(9+19)</annotation>
</semantics>
</math>. This produces a total of <math id="A1.SS2.p1.m3" alttext="3c" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>3</mn>
<mo lspace="0em" rspace="0em">​</mo>
<mi>c</mi>
</mrow>
<annotation encoding="application/x-tex">3c</annotation>
</semantics>
</math> output values. The multiplication in (2) allows training weights that work across multiple board sizes, and the subtraction of <math id="A1.SS2.p1.m4" alttext="b_{\text{avg}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>b</mi>
<mtext>avg</mtext>
</msub>
<annotation encoding="application/x-tex">b_{\text{avg}}</annotation>
</semantics>
</math> and scaling by <math id="A1.SS2.p1.m5" alttext="1/10" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>1</mn>
<mo>/</mo>
<mn>10</mn>
</mrow>
<annotation encoding="application/x-tex">1/10</annotation>
</semantics>
</math> improve orthogonality and ensure values remain near unit scale. In the _value head_, (3) is replaced with the mean of each channel multiplied by <math id="A1.SS2.p1.m6" alttext="\frac{1}{100}((b-b_{\text{avg}})^{2}-\sigma^{2})" display="inline" intent=":literal">
<semantics>
<mrow>
<mfrac>
<mn>1</mn>
<mn>100</mn>
</mfrac>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<msup>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mi>b</mi>
<mo>−</mo>
<msub>
<mi>b</mi>
<mtext>avg</mtext>
</msub>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mn>2</mn>
</msup>
<mo>−</mo>
<msup>
<mi>σ</mi>
<mn>2</mn>
</msup>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\frac{1}{100}((b-b_{\text{avg}})^{2}-\sigma^{2})</annotation>
</semantics>
</math> where <math id="A1.SS2.p1.m7" alttext="\sigma^{2}=\frac{1}{11}\sum_{b^{\prime}=9}^{19}(b^{\prime}-b_{\text{avg}})^{2}" display="inline" intent=":literal">
<semantics>
<mrow>
<msup>
<mi>σ</mi>
<mn>2</mn>
</msup>
<mo>=</mo>
<mrow>
<mfrac>
<mn>1</mn>
<mn>11</mn>
</mfrac>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<msubsup>
<mo rspace="0em">∑</mo>
<mrow>
<msup>
<mi>b</mi>
<mo>′</mo>
</msup>
<mo>=</mo>
<mn>9</mn>
</mrow>
<mn>19</mn>
</msubsup>
<msup>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<msup>
<mi>b</mi>
<mo>′</mo>
</msup>
<mo>−</mo>
<msub>
<mi>b</mi>
<mtext>avg</mtext>
</msub>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mn>2</mn>
</msup>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\sigma^{2}=\frac{1}{11}\sum_{b^{\prime}=9}^{19}(b^{\prime}-b_{\text{avg}})^{2}</annotation>
</semantics>
</math>. This is since the value head computes values like score difference that need to scale quadratically with board width. As before, subtracting <math id="A1.SS2.p1.m8" alttext="\sigma^{2}" display="inline" intent=":literal">
<semantics>
<msup>
<mi>σ</mi>
<mn>2</mn>
</msup>
<annotation encoding="application/x-tex">\sigma^{2}</annotation>
</semantics>
</math> and scaling improves orthogonality and normality.
Using such layers, a _global pooling bias structure_ takes input tensors <math id="A1.SS2.p2.m1" alttext="X" display="inline" intent=":literal">
<semantics>
<mi>X</mi>
<annotation encoding="application/x-tex">X</annotation>
</semantics>
</math> (shape <math id="A1.SS2.p2.m2" alttext="b\times b\times c_{X}" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<msub>
<mi>c</mi>
<mi>X</mi>
</msub>
</mrow>
<annotation encoding="application/x-tex">b\times b\times c_{X}</annotation>
</semantics>
</math>) and <math id="A1.SS2.p2.m3" alttext="G" display="inline" intent=":literal">
<semantics>
<mi>G</mi>
<annotation encoding="application/x-tex">G</annotation>
</semantics>
</math> (shape <math id="A1.SS2.p2.m4" alttext="b\times b\times c_{G}" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<mi>b</mi>
<mo lspace="0.222em" rspace="0.222em">×</mo>
<msub>
<mi>c</mi>
<mi>G</mi>
</msub>
</mrow>
<annotation encoding="application/x-tex">b\times b\times c_{G}</annotation>
</semantics>
</math>) and consists of:
*   •
    A batch normalization layer and ReLU activation applied to <math id="A1.I2.i1.p1.m1" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math> (output shape <math id="A1.I2.i1.p1.m2" alttext="b\times b\times c_{G}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>G</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{G}</annotation>
    </semantics>
    </math>).
*   •
    A global pooling layer (output shape <math id="A1.I2.i2.p1.m1" alttext="3c_{G}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>3</mn>
    <mo lspace="0em" rspace="0em">​</mo>
    <msub>
    <mi>c</mi>
    <mi>G</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">3c_{G}</annotation>
    </semantics>
    </math>).
*   •
    A fully connected layer to <math id="A1.I2.i3.p1.m1" alttext="c_{X}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    <annotation encoding="application/x-tex">c_{X}</annotation>
    </semantics>
    </math> outputs (output shape <math id="A1.I2.i3.p1.m2" alttext="c_{X}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    <annotation encoding="application/x-tex">c_{X}</annotation>
    </semantics>
    </math>).
*   •
    Channelwise addition with <math id="A1.I2.i4.p1.m1" alttext="X" display="inline" intent=":literal">
    <semantics>
    <mi>X</mi>
    <annotation encoding="application/x-tex">X</annotation>
    </semantics>
    </math>, treating the <math id="A1.I2.i4.p1.m2" alttext="c_{X}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    <annotation encoding="application/x-tex">c_{X}</annotation>
    </semantics>
    </math> values as per-channel biases (output shape <math id="A1.I2.i4.p1.m3" alttext="b\times b\times c_{X}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <mi>b</mi>
    <mo lspace="0.222em" rspace="0.222em">×</mo>
    <msub>
    <mi>c</mi>
    <mi>X</mi>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">b\times b\times c_{X}</annotation>
    </semantics>
    </math>).
### A.3 Trunk
The _trunk_ consists of:
*   •
    A 5x5 convolution of the binary spatial input tensor outputting <math id="A1.I3.i1.p1.m1" alttext="c" display="inline" intent=":literal">
    <semantics>
    <mi>c</mi>
    <annotation encoding="application/x-tex">c</annotation>
    </semantics>
    </math> channels. In parallel, a fully connected linear layer on the overall game state input tensor outputting <math id="A1.I3.i1.p1.m2" alttext="c" display="inline" intent=":literal">
    <semantics>
    <mi>c</mi>
    <annotation encoding="application/x-tex">c</annotation>
    </semantics>
    </math> channels, producing biases that are added channelwise to the result of the 5x5 convolution.
*   •
    A stack of <math id="A1.I3.i2.p1.m1" alttext="n" display="inline" intent=":literal">
    <semantics>
    <mi>n</mi>
    <annotation encoding="application/x-tex">n</annotation>
    </semantics>
    </math> residual blocks. All but two or three of the blocks are ordinary pre-activation ResNet blocks, consisting of the following in order:
    *   –
        A batch-normalization layer.
    *   –
        A ReLU activation function.
    *   –
        A 3x3 convolution outputting <math id="A1.I3.i2.I1.i3.p1.m1" alttext="c" display="inline" intent=":literal">
        <semantics>
        <mi>c</mi>
        <annotation encoding="application/x-tex">c</annotation>
        </semantics>
        </math> channels.
    *   –
        A batch-normalization layer.
    *   –
        A ReLU activation function.
    *   –
        A 3x3 convolution outputting <math id="A1.I3.i2.I1.i6.p1.m1" alttext="c" display="inline" intent=":literal">
        <semantics>
        <mi>c</mi>
        <annotation encoding="application/x-tex">c</annotation>
        </semantics>
        </math> channels.
    *   –
        A skip connection adding the convolution result elementwise to the input to the block.
*   •
    The remaining two or three blocks, spaced at regular intervals in the trunk, use global pooling, consisting of the following in order:
    *   –
        A batch-normalization layer.
    *   –
        A ReLU activation function.
    *   –
        A 3x3 convolution outputting <math id="A1.I3.i3.I1.i3.p1.m1" alttext="c" display="inline" intent=":literal">
        <semantics>
        <mi>c</mi>
        <annotation encoding="application/x-tex">c</annotation>
        </semantics>
        </math> channels.
    *   –
        A _global pooling bias structure_ pooling the first <math id="A1.I3.i3.I1.i4.p1.m1" alttext="c_{\text{pool}}" display="inline" intent=":literal">
        <semantics>
        <msub>
        <mi>c</mi>
        <mtext>pool</mtext>
        </msub>
        <annotation encoding="application/x-tex">c_{\text{pool}}</annotation>
        </semantics>
        </math> channels to bias the other <math id="A1.I3.i3.I1.i4.p1.m2" alttext="c-c_{\text{pool}}" display="inline" intent=":literal">
        <semantics>
        <mrow>
        <mi>c</mi>
        <mo>−</mo>
        <msub>
        <mi>c</mi>
        <mtext>pool</mtext>
        </msub>
        </mrow>
        <annotation encoding="application/x-tex">c-c_{\text{pool}}</annotation>
        </semantics>
        </math> channels.
    *   –
        A batch-normalization layer.
    *   –
        A ReLU activation function.
    *   –
        A 3x3 convolution outputting <math id="A1.I3.i3.I1.i7.p1.m1" alttext="c" display="inline" intent=":literal">
        <semantics>
        <mi>c</mi>
        <annotation encoding="application/x-tex">c</annotation>
        </semantics>
        </math> channels.
    *   –
        A skip connection adding the convolution result elementwise to the input to the block.
*   •
    At the end of the trunk, a batch-normalization layer and one more ReLU activation function.
### A.4 Policy Head
The _policy head_ consists of:
*   •
    A 1x1 convolution outputting <math id="A1.I4.i1.p1.m1" alttext="c_{\text{head}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mtext>head</mtext>
    </msub>
    <annotation encoding="application/x-tex">c_{\text{head}}</annotation>
    </semantics>
    </math> channels (“<math id="A1.I4.i1.p1.m2" alttext="P" display="inline" intent=":literal">
    <semantics>
    <mi>P</mi>
    <annotation encoding="application/x-tex">P</annotation>
    </semantics>
    </math>”) and in parallel a 1x1 convolution outputting <math id="A1.I4.i1.p1.m3" alttext="c_{\text{head}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mtext>head</mtext>
    </msub>
    <annotation encoding="application/x-tex">c_{\text{head}}</annotation>
    </semantics>
    </math> channels (“<math id="A1.I4.i1.p1.m4" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math>”).
*   •
    A _global pooling bias structure_ pooling the output of <math id="A1.I4.i2.p1.m1" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math> to bias the output of <math id="A1.I4.i2.p1.m2" alttext="P" display="inline" intent=":literal">
    <semantics>
    <mi>P</mi>
    <annotation encoding="application/x-tex">P</annotation>
    </semantics>
    </math>.
*   •
    A batch-normalization layer.
*   •
    A ReLU activation function.
*   •
    A 1x1 convolution with <math id="A1.I4.i5.p1.m1" alttext="2" display="inline" intent=":literal">
    <semantics>
    <mn>2</mn>
    <annotation encoding="application/x-tex">2</annotation>
    </semantics>
    </math> channels, outputting two policy distributions in logits over moves on each of the locations of the board. The first channel is the predicted policy <math id="A1.I4.i5.p1.m2" alttext="\hat{\pi}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{\pi}</annotation>
    </semantics>
    </math> for the current player. The second channel is the predicted policy <math id="A1.I4.i5.p1.m3" alttext="\hat{\pi}_{\text{opp}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <mtext>opp</mtext>
    </msub>
    <annotation encoding="application/x-tex">\hat{\pi}_{\text{opp}}</annotation>
    </semantics>
    </math> for _the opposing player on the subsequent turn_.
*   •
    In parallel, a fully connected linear layer from the globally pooled values of <math id="A1.I4.i6.p1.m1" alttext="G" display="inline" intent=":literal">
    <semantics>
    <mi>G</mi>
    <annotation encoding="application/x-tex">G</annotation>
    </semantics>
    </math> outputting <math id="A1.I4.i6.p1.m2" alttext="2" display="inline" intent=":literal">
    <semantics>
    <mn>2</mn>
    <annotation encoding="application/x-tex">2</annotation>
    </semantics>
    </math> values, which are the logits for the two policy distributions for making the pass move for <math id="A1.I4.i6.p1.m3" alttext="\hat{\pi}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{\pi}</annotation>
    </semantics>
    </math> and <math id="A1.I4.i6.p1.m4" alttext="\hat{\pi}_{\text{opp}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <mtext>opp</mtext>
    </msub>
    <annotation encoding="application/x-tex">\hat{\pi}_{\text{opp}}</annotation>
    </semantics>
    </math>, as the pass move is not associated with any board location.
### A.5 Value Head
The _value head_ consists of:
*   •
    A 1x1 convolution outputting <math id="A1.I5.i1.p1.m1" alttext="c_{\text{head}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>c</mi>
    <mtext>head</mtext>
    </msub>
    <annotation encoding="application/x-tex">c_{\text{head}}</annotation>
    </semantics>
    </math> channels (“<math id="A1.I5.i1.p1.m2" alttext="V" display="inline" intent=":literal">
    <semantics>
    <mi>V</mi>
    <annotation encoding="application/x-tex">V</annotation>
    </semantics>
    </math>”).
*   •
    A _global pooling layer_ of <math id="A1.I5.i2.p1.m1" alttext="V" display="inline" intent=":literal">
    <semantics>
    <mi>V</mi>
    <annotation encoding="application/x-tex">V</annotation>
    </semantics>
    </math> outputting <math id="A1.I5.i2.p1.m2" alttext="3c_{\text{head}}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>3</mn>
    <mo lspace="0em" rspace="0em">​</mo>
    <msub>
    <mi>c</mi>
    <mtext>head</mtext>
    </msub>
    </mrow>
    <annotation encoding="application/x-tex">3c_{\text{head}}</annotation>
    </semantics>
    </math> values (“<math id="A1.I5.i2.p1.m3" alttext="V_{\text{pooled}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>V</mi>
    <mtext>pooled</mtext>
    </msub>
    <annotation encoding="application/x-tex">V_{\text{pooled}}</annotation>
    </semantics>
    </math>”).
*   •
    A game-outcome subhead consisting of:
    *   –
        A fully-connected layer from <math id="A1.I5.i3.I1.i1.p1.m1" alttext="V_{\text{pooled}}" display="inline" intent=":literal">
        <semantics>
        <msub>
        <mi>V</mi>
        <mtext>pooled</mtext>
        </msub>
        <annotation encoding="application/x-tex">V_{\text{pooled}}</annotation>
        </semantics>
        </math> including bias terms outputting <math id="A1.I5.i3.I1.i1.p1.m2" alttext="c_{\text{val}}" display="inline" intent=":literal">
        <semantics>
        <msub>
        <mi>c</mi>
        <mtext>val</mtext>
        </msub>
        <annotation encoding="application/x-tex">c_{\text{val}}</annotation>
        </semantics>
        </math> values.
    *   –
        A ReLU activation function.
    *   –
        A fully-connected layer from <math id="A1.I5.i3.I1.i3.p1.m1" alttext="V_{\text{pooled}}" display="inline" intent=":literal">
        <semantics>
        <msub>
        <mi>V</mi>
        <mtext>pooled</mtext>
        </msub>
        <annotation encoding="application/x-tex">V_{\text{pooled}}</annotation>
        </semantics>
        </math> including bias terms outputting <math id="A1.I5.i3.I1.i3.p1.m2" alttext="9" display="inline" intent=":literal">
        <semantics>
        <mn>9</mn>
        <annotation encoding="application/x-tex">9</annotation>
        </semantics>
        </math> values.
        *   \*
            The first <math id="A1.I5.i3.I1.i3.I1.i1.p1.m1" alttext="3" display="inline" intent=":literal">
            <semantics>
            <mn>3</mn>
            <annotation encoding="application/x-tex">3</annotation>
            </semantics>
            </math> values are a distribution in logits whose softmax <math id="A1.I5.i3.I1.i3.I1.i1.p1.m2" alttext="\hat{z}" display="inline" intent=":literal">
            <semantics>
            <mover accent="true">
            <mi>z</mi>
            <mo>^</mo>
            </mover>
            <annotation encoding="application/x-tex">\hat{z}</annotation>
            </semantics>
            </math> predicts among the three possible game outcomes _win_, _loss_, and _no result_ (the latter being possible under non-superko rulesets in case of long-cycles).
        *   \*
            The fourth value is multiplied by 20 to produce a prediction <math id="A1.I5.i3.I1.i3.I1.i2.p1.m1" alttext="\hat{\mu}_{s}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mover accent="true">
            <mi>μ</mi>
            <mo>^</mo>
            </mover>
            <mi>s</mi>
            </msub>
            <annotation encoding="application/x-tex">\hat{\mu}_{s}</annotation>
            </semantics>
            </math> of the final score difference of the game in points1414 14 20 was chosen as an arbitrary reasonable scaling factor so that on typical data the neural net would only need to output values around unit scale, rather than tens or hundreds..
        *   \*
            The fifth value has a softplus activation applied and is then multiplied by 20 to produce an estimate <math id="A1.I5.i3.I1.i3.I1.i3.p1.m1" alttext="\hat{\sigma}_{s}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mover accent="true">
            <mi>σ</mi>
            <mo>^</mo>
            </mover>
            <mi>s</mi>
            </msub>
            <annotation encoding="application/x-tex">\hat{\sigma}_{s}</annotation>
            </semantics>
            </math> of the standard deviation of the predicted final score difference in points.
        *   \*
            The sixth through ninth values have a softplus activation applied are predictions <math id="A1.I5.i3.I1.i3.I1.i4.p1.m1" alttext="\hat{\text{rv}}_{i}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mover accent="true">
            <mtext>rv</mtext>
            <mo>^</mo>
            </mover>
            <mi>i</mi>
            </msub>
            <annotation encoding="application/x-tex">\hat{\text{rv}}_{i}</annotation>
            </semantics>
            </math> of the expected variance in the MCTS root value for different numbers of playouts1515 15 In training the weight on this head is negligibly small. It is included only to enable future research on whether MCTS can be improved by biasing search towards more “uncertain” subtrees..
        *   \*
            All predictions are from the perspective of the current player.
*   •
    An ownership subhead consisting of:
    *   –
        A 1x1 convolution of <math id="A1.I5.i4.I1.i1.p1.m1" alttext="V" display="inline" intent=":literal">
        <semantics>
        <mi>V</mi>
        <annotation encoding="application/x-tex">V</annotation>
        </semantics>
        </math> outputting 1 channel.
    *   –
        A tanh activation function.
    *   –
        The result is a prediction <math id="A1.I5.i4.I1.i3.p1.m1" alttext="\hat{o}" display="inline" intent=":literal">
        <semantics>
        <mover accent="true">
        <mi>o</mi>
        <mo>^</mo>
        </mover>
        <annotation encoding="application/x-tex">\hat{o}</annotation>
        </semantics>
        </math> of the expected ownership of each location on the board, where <math id="A1.I5.i4.I1.i3.p1.m2" alttext="1" display="inline" intent=":literal">
        <semantics>
        <mn>1</mn>
        <annotation encoding="application/x-tex">1</annotation>
        </semantics>
        </math> indicates ownership by the current player and <math id="A1.I5.i4.I1.i3.p1.m3" alttext="-1" display="inline" intent=":literal">
        <semantics>
        <mrow>
        <mo>−</mo>
        <mn>1</mn>
        </mrow>
        <annotation encoding="application/x-tex">-1</annotation>
        </semantics>
        </math> indicates ownership by the opponent.
*   •
    A final-score-distribution subhead consisting of:
    *   –
        A scaling component:
        *   \*
            A fully-connected layer from <math id="A1.I5.i5.I1.i1.I1.i1.p1.m1" alttext="V_{\text{}pooled}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mi>V</mi>
            <mrow>
            <mrow>
            </mrow>
            <mo lspace="0em" rspace="0.222em">​</mo>
            <mi>p</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>o</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>o</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>l</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>e</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>d</mi>
            </mrow>
            </msub>
            <annotation encoding="application/x-tex">V_{\text{}pooled}</annotation>
            </semantics>
            </math> including bias terms outputting <math id="A1.I5.i5.I1.i1.I1.i1.p1.m2" alttext="c_{\text{val}}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mi>c</mi>
            <mtext>val</mtext>
            </msub>
            <annotation encoding="application/x-tex">c_{\text{val}}</annotation>
            </semantics>
            </math> values.
        *   \*
            A ReLU activation function.
        *   \*
            A fully-connected layer including bias terms outputting <math id="A1.I5.i5.I1.i1.I1.i3.p1.m1" alttext="1" display="inline" intent=":literal">
            <semantics>
            <mn>1</mn>
            <annotation encoding="application/x-tex">1</annotation>
            </semantics>
            </math> value (“<math id="A1.I5.i5.I1.i1.I1.i3.p1.m2" alttext="\gamma" display="inline" intent=":literal">
            <semantics>
            <mi>γ</mi>
            <annotation encoding="application/x-tex">\gamma</annotation>
            </semantics>
            </math>”).
    *   –
        For each possible final score value <math id="A1.I5.i5.I1.i2.p1.m1" alttext="s" display="inline" intent=":literal">
        <semantics>
        <mi>s</mi>
        <annotation encoding="application/x-tex">s</annotation>
        </semantics>
        </math>:
        <table id="A1.Ex9">
        <tbody>
        <tr>
        <td>
        </td>
        <td>
        <math id="A1.Ex9.m1" alttext="s\in\{-S+0.5,-S+1.5,\dots,S-1.5,S-0.5\}" display="block" intent=":literal">
        <semantics>
        <mrow>
        <mi>s</mi>
        <mo>∈</mo>
        <mrow>
        <mo stretchy="false">{</mo>
        <mrow>
        <mrow>
        <mrow>
        <mo>−</mo>
        <mi>S</mi>
        </mrow>
        <mo>+</mo>
        <mn>0.5</mn>
        </mrow>
        <mo>,</mo>
        <mrow>
        <mrow>
        <mo>−</mo>
        <mi>S</mi>
        </mrow>
        <mo>+</mo>
        <mn>1.5</mn>
        </mrow>
        <mo>,</mo>
        <mi mathvariant="normal">…</mi>
        <mo>,</mo>
        <mrow>
        <mi>S</mi>
        <mo>−</mo>
        <mn>1.5</mn>
        </mrow>
        <mo>,</mo>
        <mrow>
        <mi>S</mi>
        <mo>−</mo>
        <mn>0.5</mn>
        </mrow>
        </mrow>
        <mo stretchy="false">}</mo>
        </mrow>
        </mrow>
        <annotation encoding="application/x-tex">s\in\{-S+0.5,-S+1.5,\dots,S-1.5,S-0.5\}</annotation>
        </semantics>
        </math>
        </td>
        <td>
        </td>
        </tr>
        </tbody>
        </table>
        where <math id="A1.I5.i5.I1.i2.p1.m2" alttext="S" display="inline" intent=":literal">
        <semantics>
        <mi>S</mi>
        <annotation encoding="application/x-tex">S</annotation>
        </semantics>
        </math> is a an upper bound for the plausible final score difference of any game1616 16 We use <math id="footnotex16.m1a" alttext="S=19*19+60" display="inline" intent=":literal">
        <semantics>
        <mrow>
        <mi>S</mi>
        <mo>=</mo>
        <mrow>
        <mrow>
        <mn>19</mn>
        <mo lspace="0.222em" rspace="0.222em">∗</mo>
        <mn>19</mn>
        </mrow>
        <mo>+</mo>
        <mn>60</mn>
        </mrow>
        </mrow>
        <annotation encoding="application/x-tex">S=19*19+60</annotation>
        </semantics>
        </math>, since <math id="footnotex16.m2a" alttext="19" display="inline" intent=":literal">
        <semantics>
        <mn>19</mn>
        <annotation encoding="application/x-tex">19</annotation>
        </semantics>
        </math> is the largest standard board size, and the extra <math id="footnotex16.m3a" alttext="60" display="inline" intent=":literal">
        <semantics>
        <mn>60</mn>
        <annotation encoding="application/x-tex">60</annotation>
        </semantics>
        </math> conservatively allows for the possibility that the winning player wins all of the board _and_ has a large number of points from _komi_., in parallel:
        *   \*
            The <math id="A1.I5.i5.I1.i2.I1.i1.p1.m1" alttext="3c_{\text{head}}" display="inline" intent=":literal">
            <semantics>
            <mrow>
            <mn>3</mn>
            <mo lspace="0em" rspace="0em">​</mo>
            <msub>
            <mi>c</mi>
            <mtext>head</mtext>
            </msub>
            </mrow>
            <annotation encoding="application/x-tex">3c_{\text{head}}</annotation>
            </semantics>
            </math> values from <math id="A1.I5.i5.I1.i2.I1.i1.p1.m2" alttext="V_{\text{}pooled}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mi>V</mi>
            <mrow>
            <mrow>
            </mrow>
            <mo lspace="0em" rspace="0.222em">​</mo>
            <mi>p</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>o</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>o</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>l</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>e</mi>
            <mo lspace="0em" rspace="0em">​</mo>
            <mi>d</mi>
            </mrow>
            </msub>
            <annotation encoding="application/x-tex">V_{\text{}pooled}</annotation>
            </semantics>
            </math> are concatenated with two additional values:
            <table id="A1.Ex10">
            <tbody>
            <tr>
            <td>
            </td>
            <td>
            <math id="A1.Ex10.m1" alttext="(0.05*s,\text{Parity}(s)-0.5)" display="block" intent=":literal">
            <semantics>
            <mrow>
            <mo stretchy="false">(</mo>
            <mrow>
            <mn>0.05</mn>
            <mo lspace="0.222em" rspace="0.222em">∗</mo>
            <mi>s</mi>
            </mrow>
            <mo>,</mo>
            <mrow>
            <mrow>
            <mtext>Parity</mtext>
            <mo lspace="0em" rspace="0em">​</mo>
            <mrow>
            <mo stretchy="false">(</mo>
            <mi>s</mi>
            <mo stretchy="false">)</mo>
            </mrow>
            </mrow>
            <mo>−</mo>
            <mn>0.5</mn>
            </mrow>
            <mo stretchy="false">)</mo>
            </mrow>
            <annotation encoding="application/x-tex">(0.05*s,\text{Parity}(s)-0.5)</annotation>
            </semantics>
            </math>
            </td>
            <td>
            </td>
            </tr>
            </tbody>
            </table>
            <math id="A1.I5.i5.I1.i2.I1.i1.p1.m3" alttext="0.05" display="inline" intent=":literal">
            <semantics>
            <mn>0.05</mn>
            <annotation encoding="application/x-tex">0.05</annotation>
            </semantics>
            </math> is an arbitrary reasonable scaling factor so that these values vary closer to unit scale. <math id="A1.I5.i5.I1.i2.I1.i1.p1.m4" alttext="\text{Parity}(s)" display="inline" intent=":literal">
            <semantics>
            <mrow>
            <mtext>Parity</mtext>
            <mo lspace="0em" rspace="0em">​</mo>
            <mrow>
            <mo stretchy="false">(</mo>
            <mi>s</mi>
            <mo stretchy="false">)</mo>
            </mrow>
            </mrow>
            <annotation encoding="application/x-tex">\text{Parity}(s)</annotation>
            </semantics>
            </math> is the binary indicator of whether a score value is normally possible or not due to parity of the board size and komi1717 17 In Go, usually every point on the board is owned by one player or the other in a finished game, so the final score difference varies only in increments of 2 and half of values only rarely occur. Such a parity component is very hard for a neural net to learn on its own. But this feature is mostly for cosmetic purposes, omitting it should have little effect on overall strength)..
        *   \*
            A fully-connected layer (sharing weights across all <math id="A1.I5.i5.I1.i2.I1.i2.p1.m1" alttext="s" display="inline" intent=":literal">
            <semantics>
            <mi>s</mi>
            <annotation encoding="application/x-tex">s</annotation>
            </semantics>
            </math>) from the <math id="A1.I5.i5.I1.i2.I1.i2.p1.m2" alttext="3c_{\text{head}}+2" display="inline" intent=":literal">
            <semantics>
            <mrow>
            <mrow>
            <mn>3</mn>
            <mo lspace="0em" rspace="0em">​</mo>
            <msub>
            <mi>c</mi>
            <mtext>head</mtext>
            </msub>
            </mrow>
            <mo>+</mo>
            <mn>2</mn>
            </mrow>
            <annotation encoding="application/x-tex">3c_{\text{head}}+2</annotation>
            </semantics>
            </math> values including bias terms outputting <math id="A1.I5.i5.I1.i2.I1.i2.p1.m3" alttext="c_{\text{val}}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mi>c</mi>
            <mtext>val</mtext>
            </msub>
            <annotation encoding="application/x-tex">c_{\text{val}}</annotation>
            </semantics>
            </math> values.
        *   \*
            A ReLU activation function.
        *   \*
            A fully-connected layer (sharing weights across all <math id="A1.I5.i5.I1.i2.I1.i4.p1.m1" alttext="s" display="inline" intent=":literal">
            <semantics>
            <mi>s</mi>
            <annotation encoding="application/x-tex">s</annotation>
            </semantics>
            </math>) from <math id="A1.I5.i5.I1.i2.I1.i4.p1.m2" alttext="V_{\text{pooled}}" display="inline" intent=":literal">
            <semantics>
            <msub>
            <mi>V</mi>
            <mtext>pooled</mtext>
            </msub>
            <annotation encoding="application/x-tex">V_{\text{pooled}}</annotation>
            </semantics>
            </math> including bias terms, outputting <math id="A1.I5.i5.I1.i2.I1.i4.p1.m3" alttext="1" display="inline" intent=":literal">
            <semantics>
            <mn>1</mn>
            <annotation encoding="application/x-tex">1</annotation>
            </semantics>
            </math> value.
    *   –
        The resulting <math id="A1.I5.i5.I1.i3.p1.m1" alttext="2S" display="inline" intent=":literal">
        <semantics>
        <mrow>
        <mn>2</mn>
        <mo lspace="0em" rspace="0em">​</mo>
        <mi>S</mi>
        </mrow>
        <annotation encoding="application/x-tex">2S</annotation>
        </semantics>
        </math> values multiplied by <math id="A1.I5.i5.I1.i3.p1.m2" alttext="\text{softplus}(\gamma)" display="inline" intent=":literal">
        <semantics>
        <mrow>
        <mtext>softplus</mtext>
        <mo lspace="0em" rspace="0em">​</mo>
        <mrow>
        <mo stretchy="false">(</mo>
        <mi>γ</mi>
        <mo stretchy="false">)</mo>
        </mrow>
        </mrow>
        <annotation encoding="application/x-tex">\text{softplus}(\gamma)</annotation>
        </semantics>
        </math> are a distribution in logits whose softmax <math id="A1.I5.i5.I1.i3.p1.m3" alttext="\hat{p}_{s}" display="inline" intent=":literal">
        <semantics>
        <msub>
        <mover accent="true">
        <mi>p</mi>
        <mo>^</mo>
        </mover>
        <mi>s</mi>
        </msub>
        <annotation encoding="application/x-tex">\hat{p}_{s}</annotation>
        </semantics>
        </math> predicts the final score difference of the game in points. All predictions are from the perspective of the current player.
### A.6 Neural Net Parameters
Four different neural net sizes were used in our experiments. Table [5](#A1.T5 "Table 5 ‣ A.6 Neural Net Parameters ‣ Appendix A Neural Net Inputs and Architecture ‣ Accelerating Self-Play Learning in Go") summarizes the constants for each size. Additionally, the four different sizes used, respectively, 2, 2, 2, and 3 global pooling residual blocks in place of ordinary residual blocks, at regularly spaced intervals.
Table 5: Architectural constants for various neural net sizes.
## Appendix B Loss Function
The loss function used for neural net training in KataGo is the sum of:
*   •
    Game outcome value loss:
    <table id="A2.Ex11">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex11.m1" alttext="c_{\text{value}}\sum_{r\in\{\text{win},\text{loss}\}}z(r)\log(\hat{z}(r))" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>c</mi>
    <mtext>value</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>r</mi>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">{</mo>
    <mrow>
    <mtext>win</mtext>
    <mo>,</mo>
    <mtext>loss</mtext>
    </mrow>
    <mo stretchy="false">}</mo>
    </mrow>
    </mrow>
    </munder>
    <mrow>
    <mrow>
    <mi>z</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>r</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo lspace="0.167em" rspace="0em">​</mo>
    <mrow>
    <mi>log</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <mover accent="true">
    <mi>z</mi>
    <mo>^</mo>
    </mover>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>r</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">c_{\text{value}}\sum_{r\in\{\text{win},\text{loss}\}}z(r)\log(\hat{z}(r))</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i1.p1.m1" alttext="z" display="inline" intent=":literal">
    <semantics>
    <mi>z</mi>
    <annotation encoding="application/x-tex">z</annotation>
    </semantics>
    </math> is a one-hot encoding of whether the game was won or lost by the current player, <math id="A2.I1.i1.p1.m2" alttext="\hat{z}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>z</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{z}</annotation>
    </semantics>
    </math> is the neural net’s prediction of <math id="A2.I1.i1.p1.m3" alttext="z" display="inline" intent=":literal">
    <semantics>
    <mi>z</mi>
    <annotation encoding="application/x-tex">z</annotation>
    </semantics>
    </math>, and <math id="A2.I1.i1.p1.m4" alttext="c_{\text{value}}=1.5" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>c</mi>
    <mtext>value</mtext>
    </msub>
    <mo>=</mo>
    <mn>1.5</mn>
    </mrow>
    <annotation encoding="application/x-tex">c_{\text{value}}=1.5</annotation>
    </semantics>
    </math>.
*   •
    Policy loss:
    <table id="A2.Ex12">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex12.m1" alttext="-\sum_{m\in\text{moves}}\pi(m)\log(\hat{\pi}(m))" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo rspace="0.055em">−</mo>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>m</mi>
    <mo>∈</mo>
    <mtext>moves</mtext>
    </mrow>
    </munder>
    <mi>π</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>m</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>m</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-\sum_{m\in\text{moves}}\pi(m)\log(\hat{\pi}(m))</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i2.p1.m1" alttext="\pi" display="inline" intent=":literal">
    <semantics>
    <mi>π</mi>
    <annotation encoding="application/x-tex">\pi</annotation>
    </semantics>
    </math> is the target policy distribution and <math id="A2.I1.i2.p1.m2" alttext="\hat{\pi}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{\pi}</annotation>
    </semantics>
    </math> is the prediction of <math id="A2.I1.i2.p1.m3" alttext="\pi" display="inline" intent=":literal">
    <semantics>
    <mi>π</mi>
    <annotation encoding="application/x-tex">\pi</annotation>
    </semantics>
    </math>.
*   •
    Opponent policy loss:
    <table id="A2.Ex13">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex13.m1" alttext="-w_{\text{opp}}\sum_{m\in\text{moves}}\pi_{\text{opp}}(m)\log(\hat{\pi}_{\text{opp}}(m))" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <msub>
    <mi>w</mi>
    <mtext>opp</mtext>
    </msub>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>m</mi>
    <mo>∈</mo>
    <mtext>moves</mtext>
    </mrow>
    </munder>
    <msub>
    <mi>π</mi>
    <mtext>opp</mtext>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>m</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <msub>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <mtext>opp</mtext>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>m</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{\text{opp}}\sum_{m\in\text{moves}}\pi_{\text{opp}}(m)\log(\hat{\pi}_{\text{opp}}(m))</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i3.p1.m1" alttext="\pi_{\text{opp}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>π</mi>
    <mtext>opp</mtext>
    </msub>
    <annotation encoding="application/x-tex">\pi_{\text{opp}}</annotation>
    </semantics>
    </math> is the target opponent policy distribution, <math id="A2.I1.i3.p1.m2" alttext="\hat{\pi}_{\text{opp}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>π</mi>
    <mo>^</mo>
    </mover>
    <mtext>opp</mtext>
    </msub>
    <annotation encoding="application/x-tex">\hat{\pi}_{\text{opp}}</annotation>
    </semantics>
    </math> is the prediction of <math id="A2.I1.i3.p1.m3" alttext="\pi_{\text{opp}}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>π</mi>
    <mtext>opp</mtext>
    </msub>
    <annotation encoding="application/x-tex">\pi_{\text{opp}}</annotation>
    </semantics>
    </math>, and <math id="A2.I1.i3.p1.m4" alttext="w_{\text{opp}}=0.15" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>opp</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.15</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{opp}}=0.15</annotation>
    </semantics>
    </math>.
*   •
    Ownership loss:
    <table id="A2.Ex14">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex14.m1" alttext="-w_{o}\sum_{l\in\text{board}}\sum_{p\in\text{players}}o(l,p)\log\left(\hat{o}(l,p)\right)" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <msub>
    <mi>w</mi>
    <mi>o</mi>
    </msub>
    <munder>
    <mo movablelimits="false" rspace="0em">∑</mo>
    <mrow>
    <mi>l</mi>
    <mo>∈</mo>
    <mtext>board</mtext>
    </mrow>
    </munder>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>p</mi>
    <mo>∈</mo>
    <mtext>players</mtext>
    </mrow>
    </munder>
    <mi>o</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo>(</mo>
    <mover accent="true">
    <mi>o</mi>
    <mo>^</mo>
    </mover>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo>)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{o}\sum_{l\in\text{board}}\sum_{p\in\text{players}}o(l,p)\log\left(\hat{o}(l,p)\right)</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i4.p1.m1" alttext="o(l,p)\in\{0,0.5,1\}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mrow>
    <mi>o</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>l</mi>
    <mo>,</mo>
    <mi>p</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">{</mo>
    <mrow>
    <mn>0</mn>
    <mo>,</mo>
    <mn>0.5</mn>
    <mo>,</mo>
    <mn>1</mn>
    </mrow>
    <mo stretchy="false">}</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">o(l,p)\in\{0,0.5,1\}</annotation>
    </semantics>
    </math> indicates if <math id="A2.I1.i4.p1.m2" alttext="l" display="inline" intent=":literal">
    <semantics>
    <mi>l</mi>
    <annotation encoding="application/x-tex">l</annotation>
    </semantics>
    </math> is finally owned by <math id="A2.I1.i4.p1.m3" alttext="p" display="inline" intent=":literal">
    <semantics>
    <mi>p</mi>
    <annotation encoding="application/x-tex">p</annotation>
    </semantics>
    </math>, or is shared, <math id="A2.I1.i4.p1.m4" alttext="\hat{o}" display="inline" intent=":literal">
    <semantics>
    <mover accent="true">
    <mi>o</mi>
    <mo>^</mo>
    </mover>
    <annotation encoding="application/x-tex">\hat{o}</annotation>
    </semantics>
    </math> is the prediction of <math id="A2.I1.i4.p1.m5" alttext="o" display="inline" intent=":literal">
    <semantics>
    <mi>o</mi>
    <annotation encoding="application/x-tex">o</annotation>
    </semantics>
    </math>, and <math id="A2.I1.i4.p1.m6" alttext="w_{o}=1.5/b^{2}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mi>o</mi>
    </msub>
    <mo>=</mo>
    <mrow>
    <mn>1.5</mn>
    <mo>/</mo>
    <msup>
    <mi>b</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">w_{o}=1.5/b^{2}</annotation>
    </semantics>
    </math> where <math id="A2.I1.i4.p1.m7" alttext="b\in[9,19]" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>b</mi>
    <mo>∈</mo>
    <mrow>
    <mo stretchy="false">[</mo>
    <mrow>
    <mn>9</mn>
    <mo>,</mo>
    <mn>19</mn>
    </mrow>
    <mo stretchy="false">]</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">b\in[9,19]</annotation>
    </semantics>
    </math> is the board width.
*   •
    Score belief loss (“pdf”):
    <table id="A2.Ex15">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex15.m1" alttext="-w_{\text{spdf}}\sum_{x\in\text{possible scores}}p_{s}(x)\log(\hat{p}_{s}(x))" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <msub>
    <mi>w</mi>
    <mtext>spdf</mtext>
    </msub>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mrow>
    <mi>x</mi>
    <mo>∈</mo>
    <mtext>possible scores</mtext>
    </mrow>
    </munder>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo rspace="0.167em" stretchy="false">)</mo>
    </mrow>
    <mi>log</mi>
    <mrow>
    <mo stretchy="false">(</mo>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{\text{spdf}}\sum_{x\in\text{possible scores}}p_{s}(x)\log(\hat{p}_{s}(x))</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i5.p1.m1" alttext="p_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">p_{s}</annotation>
    </semantics>
    </math> is a one-hot encoding of the final score difference, <math id="A2.I1.i5.p1.m2" alttext="\hat{p}_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">\hat{p}_{s}</annotation>
    </semantics>
    </math> is the prediction of <math id="A2.I1.i5.p1.m3" alttext="p_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">p_{s}</annotation>
    </semantics>
    </math>, and <math id="A2.I1.i5.p1.m4" alttext="w_{\text{spdf}}=0.02" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>spdf</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.02</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{spdf}}=0.02</annotation>
    </semantics>
    </math>.
*   •
    Score belief loss (“cdf”):
    <table id="A2.Ex16">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex16.m1" alttext="w_{\text{scdf}}\sum_{x\in\text{possible scores}}\left(\sum_{y&lt;x}p_{s}(y)-\hat{p}_{s}(y)\right)^{2}" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scdf</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <munder>
    <mo movablelimits="false" rspace="0em">∑</mo>
    <mrow>
    <mi>x</mi>
    <mo>∈</mo>
    <mtext>possible scores</mtext>
    </mrow>
    </munder>
    <msup>
    <mrow>
    <mo>(</mo>
    <mrow>
    <mrow>
    <munder>
    <mo lspace="0em" movablelimits="false">∑</mo>
    <mrow>
    <mi>y</mi>
    <mo>&lt;</mo>
    <mi>x</mi>
    </mrow>
    </munder>
    <mrow>
    <msub>
    <mi>p</mi>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>y</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <mo>−</mo>
    <mrow>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>y</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <mo>)</mo>
    </mrow>
    <mn>2</mn>
    </msup>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scdf}}\sum_{x\in\text{possible scores}}\left(\sum_{y&lt;x}p_{s}(y)-\hat{p}_{s}(y)\right)^{2}</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i6.p1.m1" alttext="w_{\text{scdf}}=0.02" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scdf</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.02</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scdf}}=0.02</annotation>
    </semantics>
    </math>.
*   •
    Score belief mean self-prediction:
    <table id="A2.Ex17">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex17.m1" alttext="-w_{\text{sbreg}}\text{Huber}(\hat{\mu}_{s}-\mu_{s},\,\delta=10.0)" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>sbreg</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mtext>Huber</mtext>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <msub>
    <mover accent="true">
    <mi>μ</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo>−</mo>
    <msub>
    <mi>μ</mi>
    <mi>s</mi>
    </msub>
    </mrow>
    <mo>,</mo>
    <mrow>
    <mi>δ</mi>
    <mo>=</mo>
    <mn>10.0</mn>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{\text{sbreg}}\text{Huber}(\hat{\mu}_{s}-\mu_{s},\,\delta=10.0)</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i7.p1.m1" alttext="w_{\text{sbreg}}=0.004" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>sbreg</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.004</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{sbreg}}=0.004</annotation>
    </semantics>
    </math> and
    <table id="A2.Ex18">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex18.m1" alttext="\mu_{s}=\sum_{x}x\hat{p}_{s}(x)" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>μ</mi>
    <mi>s</mi>
    </msub>
    <mo rspace="0.111em">=</mo>
    <mrow>
    <munder>
    <mo movablelimits="false">∑</mo>
    <mi>x</mi>
    </munder>
    <mrow>
    <mi>x</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">\mu_{s}=\sum_{x}x\hat{p}_{s}(x)</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    and <math id="A2.I1.i7.p1.m2" alttext="\text{Huber}(x,\delta)" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mtext>Huber</mtext>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo>,</mo>
    <mi>δ</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">\text{Huber}(x,\delta)</annotation>
    </semantics>
    </math> is the _Huber loss function_ equal to the squared error loss <math id="A2.I1.i7.p1.m3" alttext="f(x)=1/2x^{2}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mrow>
    <mi>f</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo>=</mo>
    <mrow>
    <mrow>
    <mn>1</mn>
    <mo>/</mo>
    <mn>2</mn>
    </mrow>
    <mo lspace="0em" rspace="0em">​</mo>
    <msup>
    <mi>x</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">f(x)=1/2x^{2}</annotation>
    </semantics>
    </math> except that for <math id="A2.I1.i7.p1.m4" alttext="|x|&gt;\delta" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mrow>
    <mo stretchy="false">|</mo>
    <mi>x</mi>
    <mo stretchy="false">|</mo>
    </mrow>
    <mo>&gt;</mo>
    <mi>δ</mi>
    </mrow>
    <annotation encoding="application/x-tex">|x|&gt;\delta</annotation>
    </semantics>
    </math>, instead <math id="A2.I1.i7.p1.m5" alttext="\text{Huber}(x,\delta)=f(\delta)+(|x|-\delta)\frac{df}{dx}(\delta)" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mrow>
    <mtext>Huber</mtext>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo>,</mo>
    <mi>δ</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo>=</mo>
    <mrow>
    <mrow>
    <mi>f</mi>
    <mo>⁡</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>δ</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    <mo>+</mo>
    <mrow>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <mrow>
    <mo stretchy="false">|</mo>
    <mi>x</mi>
    <mo stretchy="false">|</mo>
    </mrow>
    <mo>−</mo>
    <mi>δ</mi>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    <mo lspace="0em" rspace="0em">​</mo>
    <mfrac>
    <mrow>
    <mi>d</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <mi>f</mi>
    </mrow>
    <mrow>
    <mi>d</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <mi>x</mi>
    </mrow>
    </mfrac>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>δ</mi>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">\text{Huber}(x,\delta)=f(\delta)+(|x|-\delta)\frac{df}{dx}(\delta)</annotation>
    </semantics>
    </math>. This avoids some cases of divergence in training due to large errors just after initialization, but otherwise is exactly identical to a plain squared error beyond the earliest steps of training.
    Note that neural net is predicting itself - i.e. this is a regularization term for an otherwise unanchored output <math id="A2.I1.i7.p2.m1" alttext="\hat{\mu}_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>μ</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">\hat{\mu}_{s}</annotation>
    </semantics>
    </math> to roughly equal to the mean score implied by the neural net’s full score belief distribution. The neural net easily learns to make this output highly consistent with its own score belief1818 18 KataGo’s play engine uses a separate GPU implementation so as to run independently of TensorFlow, and these self-prediction outputs allow convenient access to the mean and variance without needing to re-implement the score belief head. Also for technical reasons relating to tree re-use, using only the first and second moments instead of the full distribution is convenient..
*   •
    Score belief standard deviation self-prediction:
    <table id="A2.Ex19">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex19.m1" alttext="-w_{\text{sbreg}}\text{Huber}(\hat{\sigma}_{s}-\sigma_{s},\,\delta=10.0)" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mo>−</mo>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>sbreg</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mtext>Huber</mtext>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <msub>
    <mover accent="true">
    <mi>σ</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo>−</mo>
    <msub>
    <mi>σ</mi>
    <mi>s</mi>
    </msub>
    </mrow>
    <mo>,</mo>
    <mrow>
    <mi>δ</mi>
    <mo>=</mo>
    <mn>10.0</mn>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <annotation encoding="application/x-tex">-w_{\text{sbreg}}\text{Huber}(\hat{\sigma}_{s}-\sigma_{s},\,\delta=10.0)</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where
    <table id="A2.Ex20">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex20.m1" alttext="\sigma_{s}=\left(\,\sum_{x}(x-\mu)^{2}\hat{p}_{s}(x)\,\right)^{1/2}" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>σ</mi>
    <mi>s</mi>
    </msub>
    <mo>=</mo>
    <msup>
    <mrow>
    <mo>(</mo>
    <mrow>
    <munder>
    <mo movablelimits="false" rspace="0em">∑</mo>
    <mi>x</mi>
    </munder>
    <mrow>
    <msup>
    <mrow>
    <mo stretchy="false">(</mo>
    <mrow>
    <mi>x</mi>
    <mo>−</mo>
    <mi>μ</mi>
    </mrow>
    <mo stretchy="false">)</mo>
    </mrow>
    <mn>2</mn>
    </msup>
    <mo lspace="0em" rspace="0em">​</mo>
    <msub>
    <mover accent="true">
    <mi>p</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <mrow>
    <mo stretchy="false">(</mo>
    <mi>x</mi>
    <mo rspace="0.170em" stretchy="false">)</mo>
    </mrow>
    </mrow>
    </mrow>
    <mo>)</mo>
    </mrow>
    <mrow>
    <mn>1</mn>
    <mo>/</mo>
    <mn>2</mn>
    </mrow>
    </msup>
    </mrow>
    <annotation encoding="application/x-tex">\sigma_{s}=\left(\,\sum_{x}(x-\mu)^{2}\hat{p}_{s}(x)\,\right)^{1/2}</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    Similarly, the neural net is predicting itself - i.e. this is a regularization term for an otherwise unanchored output <math id="A2.I1.i8.p1.m1" alttext="\hat{\sigma}_{s}" display="inline" intent=":literal">
    <semantics>
    <msub>
    <mover accent="true">
    <mi>σ</mi>
    <mo>^</mo>
    </mover>
    <mi>s</mi>
    </msub>
    <annotation encoding="application/x-tex">\hat{\sigma}_{s}</annotation>
    </semantics>
    </math> to roughly equal to the standard deviation of the neural net’s full score belief distribution. The neural net easily learns to make this output highly consistent with its own score belief1818 18 KataGo’s play engine uses a separate GPU implementation so as to run independently of TensorFlow, and these self-prediction outputs allow convenient access to the mean and variance without needing to re-implement the score belief head. Also for technical reasons relating to tree re-use, using only the first and second moments instead of the full distribution is convenient..
*   •
    Score belief scaling penalty:
    <table id="A2.Ex21">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex21.m1" alttext="w_{\text{scale}}\gamma^{2}" display="block" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scale</mtext>
    </msub>
    <mo lspace="0em" rspace="0em">​</mo>
    <msup>
    <mi>γ</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scale}}\gamma^{2}</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i9.p1.m1" alttext="\gamma" display="inline" intent=":literal">
    <semantics>
    <mi>γ</mi>
    <annotation encoding="application/x-tex">\gamma</annotation>
    </semantics>
    </math> is the activation strength of the internal scaling of the score belief and <math id="A2.I1.i9.p1.m2" alttext="w_{\text{scale}}=0.0005" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>w</mi>
    <mtext>scale</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.0005</mn>
    </mrow>
    <annotation encoding="application/x-tex">w_{\text{scale}}=0.0005</annotation>
    </semantics>
    </math>. This prevents some cases of training instability involving the multiplicative behavior of <math id="A2.I1.i9.p1.m3" alttext="\gamma" display="inline" intent=":literal">
    <semantics>
    <mi>γ</mi>
    <annotation encoding="application/x-tex">\gamma</annotation>
    </semantics>
    </math> on the belief confidence where <math id="A2.I1.i9.p1.m4" alttext="\gamma" display="inline" intent=":literal">
    <semantics>
    <mi>γ</mi>
    <annotation encoding="application/x-tex">\gamma</annotation>
    </semantics>
    </math> grows too large, but otherwise should have little overall effect on training.
*   •
    L2 penalty:
    <table id="A2.Ex22">
    <tbody>
    <tr>
    <td>
    </td>
    <td>
    <math id="A2.Ex22.m1" alttext="c||\theta||^{2}" display="block" intent=":literal">
    <semantics>
    <mrow>
    <mi>c</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <msup>
    <mrow>
    <mo stretchy="false">‖</mo>
    <mi>θ</mi>
    <mo stretchy="false">‖</mo>
    </mrow>
    <mn>2</mn>
    </msup>
    </mrow>
    <annotation encoding="application/x-tex">c||\theta||^{2}</annotation>
    </semantics>
    </math>
    </td>
    <td>
    </td>
    </tr>
    </tbody>
    </table>
    where <math id="A2.I1.i10.p1.m1" alttext="\theta" display="inline" intent=":literal">
    <semantics>
    <mi>θ</mi>
    <annotation encoding="application/x-tex">\theta</annotation>
    </semantics>
    </math> are the model parameters and <math id="A2.I1.i10.p1.m2" alttext="c=0.00003" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>c</mi>
    <mo>=</mo>
    <mn>0.00003</mn>
    </mrow>
    <annotation encoding="application/x-tex">c=0.00003</annotation>
    </semantics>
    </math>, so as to bound the weight scale and ensure that the effective learning rate does not decay due to batch normalization’s inability to constrain weight magnitudes.
KataGo also implements a term for predicting the variance of the MCTS root value intended for future MCTS research, but in all cases this term was used only with negligible or zero weight.
The coefficients on these new auxiliary loss terms were mostly guesses chosen so that empirical observed average gradients and loss values from them in training would be, e.g. anywhere from ten to forty percent as large as those from the main policy and value head terms - neither too small to affect training, nor too large and exceeding them. Beyond these initial guessed weights, they were NOT carefully tuned, since we could afford only a limited number of test runs. Although better tuning would likely help, such arbitrary reasonable values already appeared to give immediate and significant improvements.
## Appendix C Training Details
In total, KataGo’s main run lasted for 19 days using 16 V100 GPUs for self-play for the first two days and increasing to 24 V100 GPUs afterwards, and 2 V100 GPUs for gating, one V100 GPU for neural net training, and additionally one V100 GPU for neural net training when running the next larger size concurrently on the same data. It generated about 241 million training samples across 4.2 million games, across four neural net sizes, as summarized in Tables [6](#A3.T6 "Table 6 ‣ Appendix C Training Details ‣ Accelerating Self-Play Learning in Go") and [7](#A3.T7 "Table 7 ‣ Appendix C Training Details ‣ Accelerating Self-Play Learning in Go").
Table 6: Training time of the strongest neural net of each size in KataGo’s main run. “Days” is the time of finishing a size and switching to the next larger size , “Train Steps” indicates cumulative gradient steps taken measured in samples, “Samples” and “Games” indicate cumulative self-play data samples and games generated.
Table 7: Approximate strength of the strongest neural net of each size in KataGo’s main run at a search tree node cap of 1600. Elo values are versus a mix of various Leela Zero versions and ELF, anchored so that ELF is about Elo 0.
Training used a batch size of 256 and a per-sample learning rate of <math id="A3.p2.m1" alttext="6*10^{-5}" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>6</mn>
<mo lspace="0.222em" rspace="0.222em">∗</mo>
<msup>
<mn>10</mn>
<mrow>
<mo>−</mo>
<mn>5</mn>
</mrow>
</msup>
</mrow>
<annotation encoding="application/x-tex">6*10^{-5}</annotation>
</semantics>
</math>, or a per-batch learning rate of <math id="A3.p2.m2" alttext="256*6*10^{-5}" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>256</mn>
<mo lspace="0.222em" rspace="0.222em">∗</mo>
<mn>6</mn>
<mo lspace="0.222em" rspace="0.222em">∗</mo>
<msup>
<mn>10</mn>
<mrow>
<mo>−</mo>
<mn>5</mn>
</mrow>
</msup>
</mrow>
<annotation encoding="application/x-tex">256*6*10^{-5}</annotation>
</semantics>
</math>. However, the learning rate was lowered by a factor of <math id="A3.p2.m3" alttext="3" display="inline" intent=":literal">
<semantics>
<mn>3</mn>
<annotation encoding="application/x-tex">3</annotation>
</semantics>
</math> for the first five million samples of training steps for each neural net to reduce early training instability, as well as lowered by a factor of <math id="A3.p2.m4" alttext="10" display="inline" intent=":literal">
<semantics>
<mn>10</mn>
<annotation encoding="application/x-tex">10</annotation>
</semantics>
</math> for the final b20<math id="A3.p2.m5" alttext="\times" display="inline" intent=":literal">
<semantics>
<mo>×</mo>
<annotation encoding="application/x-tex">\times</annotation>
</semantics>
</math>c256 net after 17.5 days of training for final tuning.
Training samples were drawn uniformly from a moving window of the most recent <math id="A3.p3.m1" alttext="N_{\text{window}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>N</mi>
<mtext>window</mtext>
</msub>
<annotation encoding="application/x-tex">N_{\text{window}}</annotation>
</semantics>
</math> samples, where
<table id="A3.Ex23">
<tbody>
<tr>
<td>
</td>
<td>
<math id="A3.Ex23.m1" alttext="N_{\text{window}}=c\left(1+\beta\frac{(N_{\text{total}}/c)^{\alpha}-1}{\alpha}\right)" display="block" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>N</mi>
<mtext>window</mtext>
</msub>
<mo>=</mo>
<mrow>
<mi>c</mi>
<mo>⁡</mo>
<mrow>
<mo>(</mo>
<mrow>
<mn>1</mn>
<mo>+</mo>
<mrow>
<mi>β</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mfrac>
<mrow>
<msup>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<msub>
<mi>N</mi>
<mtext>total</mtext>
</msub>
<mo>/</mo>
<mi>c</mi>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mi>α</mi>
</msup>
<mo>−</mo>
<mn>1</mn>
</mrow>
<mi>α</mi>
</mfrac>
</mrow>
</mrow>
<mo>)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">N_{\text{window}}=c\left(1+\beta\frac{(N_{\text{total}}/c)^{\alpha}-1}{\alpha}\right)</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="A3.p3.m2" alttext="N_{\text{total}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>N</mi>
<mtext>total</mtext>
</msub>
<annotation encoding="application/x-tex">N_{\text{total}}</annotation>
</semantics>
</math> is the total number of training samples generated in the run so far, <math id="A3.p3.m3" alttext="c=\text{250,000}" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>c</mi>
<mo>=</mo>
<mtext>250,000</mtext>
</mrow>
<annotation encoding="application/x-tex">c=\text{250,000}</annotation>
</semantics>
</math> and <math id="A3.p3.m4" alttext="\alpha=0.75" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>α</mi>
<mo>=</mo>
<mn>0.75</mn>
</mrow>
<annotation encoding="application/x-tex">\alpha=0.75</annotation>
</semantics>
</math> and <math id="A3.p3.m5" alttext="\beta=0.4" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>β</mi>
<mo>=</mo>
<mn>0.4</mn>
</mrow>
<annotation encoding="application/x-tex">\beta=0.4</annotation>
</semantics>
</math>. Though appearing complex, this is simply the sublinear curve <math id="A3.p3.m6" alttext="f(n)=n^{\alpha}" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>f</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>n</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<msup>
<mi>n</mi>
<mi>α</mi>
</msup>
</mrow>
<annotation encoding="application/x-tex">f(n)=n^{\alpha}</annotation>
</semantics>
</math> but rescaled so that <math id="A3.p3.m7" alttext="f(c)=c" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>f</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mi>c</mi>
</mrow>
<annotation encoding="application/x-tex">f(c)=c</annotation>
</semantics>
</math> and <math id="A3.p3.m8" alttext="f^{\prime}(c)=\beta" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<msup>
<mi>f</mi>
<mo>′</mo>
</msup>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>c</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mi>β</mi>
</mrow>
<annotation encoding="application/x-tex">f^{\prime}(c)=\beta</annotation>
</semantics>
</math>.
## Appendix D Game Randomization and Termination
KataGo randomizes in a variety of ways to ensure diverse training data so as to generalize across a wide range of rulesets, board sizes, and extreme match conditions, including handicap games and positions arising from mistakes or alternative moves in human games that would not occur in self-play.
*   •
    Games are randomized uniformly between positional versus situational superko rules, and between suicide moves allowed versus disallowed.
*   •
    Games are randomized in board size, with 37.5% of games on 19x19 and increasing in KataGo’s main run to 50% of games after two days of training. The remaining games are triangularly distributed from 9x9 to 18x18, with frequency proportional to <math id="A4.I1.i2.p1.m1" alttext="1,2,\dots,10" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>1</mn>
    <mo>,</mo>
    <mn>2</mn>
    <mo>,</mo>
    <mi mathvariant="normal">…</mi>
    <mo>,</mo>
    <mn>10</mn>
    </mrow>
    <annotation encoding="application/x-tex">1,2,\dots,10</annotation>
    </semantics>
    </math>.
*   •
    Rather than using only a standard komi of <math id="A4.I1.i3.p1.m1" alttext="7.5" display="inline" intent=":literal">
    <semantics>
    <mn>7.5</mn>
    <annotation encoding="application/x-tex">7.5</annotation>
    </semantics>
    </math>, komi is randomized by drawing from a normal distribution with mean <math id="A4.I1.i3.p1.m2" alttext="7" display="inline" intent=":literal">
    <semantics>
    <mn>7</mn>
    <annotation encoding="application/x-tex">7</annotation>
    </semantics>
    </math> and standard deviation <math id="A4.I1.i3.p1.m3" alttext="1" display="inline" intent=":literal">
    <semantics>
    <mn>1</mn>
    <annotation encoding="application/x-tex">1</annotation>
    </semantics>
    </math>, truncated to 3 standard deviations and rounding to the nearest integer or half-integer. However, <math id="A4.I1.i3.p1.m4" alttext="5\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>5</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">5\%</annotation>
    </semantics>
    </math> of the time, a standard deviation of <math id="A4.I1.i3.p1.m5" alttext="10" display="inline" intent=":literal">
    <semantics>
    <mn>10</mn>
    <annotation encoding="application/x-tex">10</annotation>
    </semantics>
    </math> is used instead, to give experience with highly unusual values of komi.
*   •
    To enable experience with handicap game positions, <math id="A4.I1.i4.p1.m1" alttext="5\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>5</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">5\%</annotation>
    </semantics>
    </math> of games are played as handicap games, where Black gets a random number of additional free moves at the start of the game, chosen randomly using the raw policy probabilities. Of those games, <math id="A4.I1.i4.p1.m2" alttext="90\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>90</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">90\%</annotation>
    </semantics>
    </math> adjust komi to compensate White for Black’s advantage based on the neural net’s predicted final score difference. The maximum number of free Black moves is <math id="A4.I1.i4.p1.m3" alttext="0" display="inline" intent=":literal">
    <semantics>
    <mn>0</mn>
    <annotation encoding="application/x-tex">0</annotation>
    </semantics>
    </math> (no handicap) for board sizes 9 and 10, <math id="A4.I1.i4.p1.m4" alttext="1" display="inline" intent=":literal">
    <semantics>
    <mn>1</mn>
    <annotation encoding="application/x-tex">1</annotation>
    </semantics>
    </math> for board sizes 11 to 14, <math id="A4.I1.i4.p1.m5" alttext="2" display="inline" intent=":literal">
    <semantics>
    <mn>2</mn>
    <annotation encoding="application/x-tex">2</annotation>
    </semantics>
    </math> for board sizes 15 to 18, and <math id="A4.I1.i4.p1.m6" alttext="3" display="inline" intent=":literal">
    <semantics>
    <mn>3</mn>
    <annotation encoding="application/x-tex">3</annotation>
    </semantics>
    </math> for board size 19.
*   •
    To initialize each game and ensure opening variety, the first <math id="A4.I1.i5.p1.m1" alttext="r" display="inline" intent=":literal">
    <semantics>
    <mi>r</mi>
    <annotation encoding="application/x-tex">r</annotation>
    </semantics>
    </math> moves of a game are played randomly directly proportionally to the raw policy distribution of the net, where <math id="A4.I1.i5.p1.m2" alttext="r" display="inline" intent=":literal">
    <semantics>
    <mi>r</mi>
    <annotation encoding="application/x-tex">r</annotation>
    </semantics>
    </math> is drawn from an exponential distribution with mean <math id="A4.I1.i5.p1.m3" alttext="0.04*b^{2}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>0.04</mn>
    <mo lspace="0.222em" rspace="0.222em">∗</mo>
    <msup>
    <mi>b</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    <annotation encoding="application/x-tex">0.04*b^{2}</annotation>
    </semantics>
    </math>. where <math id="A4.I1.i5.p1.m4" alttext="b" display="inline" intent=":literal">
    <semantics>
    <mi>b</mi>
    <annotation encoding="application/x-tex">b</annotation>
    </semantics>
    </math> is the width of the board, and during the game, moves are selected proportionally to the target-pruned MCTS playout distribution raised to the power of <math id="A4.I1.i5.p1.m5" alttext="1/T" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>1</mn>
    <mo>/</mo>
    <mi>T</mi>
    </mrow>
    <annotation encoding="application/x-tex">1/T</annotation>
    </semantics>
    </math> where <math id="A4.I1.i5.p1.m6" alttext="T" display="inline" intent=":literal">
    <semantics>
    <mi>T</mi>
    <annotation encoding="application/x-tex">T</annotation>
    </semantics>
    </math> is a temperature constant. <math id="A4.I1.i5.p1.m7" alttext="T" display="inline" intent=":literal">
    <semantics>
    <mi>T</mi>
    <annotation encoding="application/x-tex">T</annotation>
    </semantics>
    </math> begins at <math id="A4.I1.i5.p1.m8" alttext="0.8" display="inline" intent=":literal">
    <semantics>
    <mn>0.8</mn>
    <annotation encoding="application/x-tex">0.8</annotation>
    </semantics>
    </math> and decays smoothly to <math id="A4.I1.i5.p1.m9" alttext="0.2" display="inline" intent=":literal">
    <semantics>
    <mn>0.2</mn>
    <annotation encoding="application/x-tex">0.2</annotation>
    </semantics>
    </math>, with a halflife in turns equal to the width of the board <math id="A4.I1.i5.p1.m10" alttext="b" display="inline" intent=":literal">
    <semantics>
    <mi>b</mi>
    <annotation encoding="application/x-tex">b</annotation>
    </semantics>
    </math>. These achieve essentially the same result to AlphaZero or ELF’s temperature scaling in the first 30 moves of the game, except scaling with board size and varying more smoothly.
*   •
    In <math id="A4.I1.i6.p1.m1" alttext="2.5\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>2.5</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">2.5\%</annotation>
    </semantics>
    </math> of positions, the game is branched to try an alternative move drawn randomly from the policy of the net <math id="A4.I1.i6.p1.m2" alttext="70\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>70</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">70\%</annotation>
    </semantics>
    </math> of the time with temperature <math id="A4.I1.i6.p1.m3" alttext="1" display="inline" intent=":literal">
    <semantics>
    <mn>1</mn>
    <annotation encoding="application/x-tex">1</annotation>
    </semantics>
    </math>, <math id="A4.I1.i6.p1.m4" alttext="25\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>25</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">25\%</annotation>
    </semantics>
    </math> of the time with temperature <math id="A4.I1.i6.p1.m5" alttext="2" display="inline" intent=":literal">
    <semantics>
    <mn>2</mn>
    <annotation encoding="application/x-tex">2</annotation>
    </semantics>
    </math>, and otherwise with temperature infinity. A full search is performed to produce a policy training sample (the <math id="A4.I1.i6.p1.m6" alttext="MCTS" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mi>M</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <mi>C</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <mi>T</mi>
    <mo lspace="0em" rspace="0em">​</mo>
    <mi>S</mi>
    </mrow>
    <annotation encoding="application/x-tex">MCTS</annotation>
    </semantics>
    </math> search winrate is used for the game outcome target and the score and ownership targets are left unconstrained). This ensures that there is a small percentage of training data on how to respond to or refute moves that a full search might not play. Recursively, a random quarter of these branches are continued for an additional move.
*   •
    In <math id="A4.I1.i7.p1.m1" alttext="5\%" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>5</mn>
    <mo>%</mo>
    </mrow>
    <annotation encoding="application/x-tex">5\%</annotation>
    </semantics>
    </math> of games, the game is branched after the first <math id="A4.I1.i7.p1.m2" alttext="r" display="inline" intent=":literal">
    <semantics>
    <mi>r</mi>
    <annotation encoding="application/x-tex">r</annotation>
    </semantics>
    </math> turns where <math id="A4.I1.i7.p1.m3" alttext="r" display="inline" intent=":literal">
    <semantics>
    <mi>r</mi>
    <annotation encoding="application/x-tex">r</annotation>
    </semantics>
    </math> is drawn from an exponential distribution with mean <math id="A4.I1.i7.p1.m4" alttext="0.025*b^{2}" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <mn>0.025</mn>
    <mo lspace="0.222em" rspace="0.222em">∗</mo>
    <msup>
    <mi>b</mi>
    <mn>2</mn>
    </msup>
    </mrow>
    <annotation encoding="application/x-tex">0.025*b^{2}</annotation>
    </semantics>
    </math>. Between <math id="A4.I1.i7.p1.m5" alttext="3" display="inline" intent=":literal">
    <semantics>
    <mn>3</mn>
    <annotation encoding="application/x-tex">3</annotation>
    </semantics>
    </math> and <math id="A4.I1.i7.p1.m6" alttext="10" display="inline" intent=":literal">
    <semantics>
    <mn>10</mn>
    <annotation encoding="application/x-tex">10</annotation>
    </semantics>
    </math> moves are chosen uniformly at random, each given a single neural net evaluation, and the best one is played. Komi is adjusted to be fair. The game is then played to completion as normal. This ensures that there is always a small percentage of games with highly unusual openings.
Except for introducing a minimum necessary amount of entropy, the above settings very likely have only a limited effect on overall learning efficiency and strength. They were used primarily so that KataGo would have experience with alternate rules, komi values, handicap openings, and positions where both sides have played highly suboptimally in ways that would never normally occur in high-level play, making it more effective as a tool for human amateur game analysis.
Additionally, unlike in AlphaZero or in ELF, games are played to completion without resignation. However, during self-play if for 5 consecutive turns, the MCTS winrate estimate <math id="A4.p4.m1" alttext="p" display="inline" intent=":literal">
<semantics>
<mi>p</mi>
<annotation encoding="application/x-tex">p</annotation>
</semantics>
</math> for the losing side has been less than 5%, then to finish the game faster the number of visits is capped to <math id="A4.p4.m2" alttext="\lambda n+(1-\lambda)N" display="inline" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>λ</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mi>n</mi>
</mrow>
<mo>+</mo>
<mrow>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mn>1</mn>
<mo>−</mo>
<mi>λ</mi>
</mrow>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mi>N</mi>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\lambda n+(1-\lambda)N</annotation>
</semantics>
</math> where <math id="A4.p4.m3" alttext="n" display="inline" intent=":literal">
<semantics>
<mi>n</mi>
<annotation encoding="application/x-tex">n</annotation>
</semantics>
</math> and <math id="A4.p4.m4" alttext="N" display="inline" intent=":literal">
<semantics>
<mi>N</mi>
<annotation encoding="application/x-tex">N</annotation>
</semantics>
</math> are the small and large limits used in playout cap randomization and <math id="A4.p4.m5" alttext="\lambda=p/0.05" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>λ</mi>
<mo>=</mo>
<mrow>
<mi>p</mi>
<mo>/</mo>
<mn>0.05</mn>
</mrow>
</mrow>
<annotation encoding="application/x-tex">\lambda=p/0.05</annotation>
</semantics>
</math> is the proportion of the way that <math id="A4.p4.m6" alttext="p" display="inline" intent=":literal">
<semantics>
<mi>p</mi>
<annotation encoding="application/x-tex">p</annotation>
</semantics>
</math> is from 5% to 0%. Additionally, training samples are recorded with only <math id="A4.p4.m7" alttext="0.1+0.9\,\lambda" display="inline" intent=":literal">
<semantics>
<mrow>
<mn>0.1</mn>
<mo>+</mo>
<mrow>
<mn>0.9</mn>
<mo lspace="0.170em" rspace="0em">​</mo>
<mi>λ</mi>
</mrow>
</mrow>
<annotation encoding="application/x-tex">0.1+0.9\,\lambda</annotation>
</semantics>
</math> probability, stochastically downweighting training on positions where AlphaZero would have resigned.
Relative to resignation, continuing play with reduced visit caps costs only slightly more but results in cleaner and less biased training targets, reduces infrastructural complexity such as monitoring for the rate of incorrect resignations, and enables the final ownership and final score targets to be easily computed. Since KataGo secondarily optimizes for score rather than just win/loss (see Appendix [F](#A6 "Appendix F Score Maximization ‣ Accelerating Self-Play Learning in Go")), continued play itself also still provides some learning value since optimizing score can give a good signal even in won/lost positions.
## Appendix E Gating
Similar to AlphaGoZero, candidate neural nets must pass a _gating_ test to become the new net for self-play. Gating in KataGo is fairly lightweight - candidates need only win at least 100 out of 200 games against the current self-play neural net. Gating games use a fixed cap of 300 search tree nodes (increasing in KataGo’s main run to 400 after 2 days), with the following parameter changes to minimize noise and maximize performance:
*   •
    The rules and board size are still randomized but komi is not randomized and is fixed at <math id="A5.I1.i1.p1.m1" alttext="7.5" display="inline" intent=":literal">
    <semantics>
    <mn>7.5</mn>
    <annotation encoding="application/x-tex">7.5</annotation>
    </semantics>
    </math>.
*   •
    Handicap games and branching are disabled.
*   •
    From the first turn, moves are played using full search rather than using the raw policy to play some of the first moves.
*   •
    The temperature <math id="A5.I1.i4.p1.m1" alttext="T" display="inline" intent=":literal">
    <semantics>
    <mi>T</mi>
    <annotation encoding="application/x-tex">T</annotation>
    </semantics>
    </math> for selecting a move based on the MCTS playout distribution starts at <math id="A5.I1.i4.p1.m2" alttext="0.5" display="inline" intent=":literal">
    <semantics>
    <mn>0.5</mn>
    <annotation encoding="application/x-tex">0.5</annotation>
    </semantics>
    </math> instead of <math id="A5.I1.i4.p1.m3" alttext="0.8" display="inline" intent=":literal">
    <semantics>
    <mn>0.8</mn>
    <annotation encoding="application/x-tex">0.8</annotation>
    </semantics>
    </math>.
*   •
    Dirichlet noise and forced playouts and visit cap oscillation are disabled, tree reuse is enabled.
*   •
    The root uses <math id="A5.I1.i6.p1.m1" alttext="c_{\text{FPU}}=0.2" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>c</mi>
    <mtext>FPU</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.2</mn>
    </mrow>
    <annotation encoding="application/x-tex">c_{\text{FPU}}=0.2</annotation>
    </semantics>
    </math> just the same as the rest of the search tree instead of <math id="A5.I1.i6.p1.m2" alttext="c_{\text{FPU}}=0.0" display="inline" intent=":literal">
    <semantics>
    <mrow>
    <msub>
    <mi>c</mi>
    <mtext>FPU</mtext>
    </msub>
    <mo>=</mo>
    <mn>0.0</mn>
    </mrow>
    <annotation encoding="application/x-tex">c_{\text{FPU}}=0.0</annotation>
    </semantics>
    </math>.
*   •
    Resignation is enabled, occurring if both sides agree that for the last 5 turns, the worst MCTS winrate estimate <math id="A5.I1.i7.p1.m1" alttext="p" display="inline" intent=":literal">
    <semantics>
    <mi>p</mi>
    <annotation encoding="application/x-tex">p</annotation>
    </semantics>
    </math> for the losing side has on each turn been less than 5%.
## Appendix F Score Maximization
Unlike most other Go bots learning from self-play, KataGo puts nonzero utility on maximizing (a dynamic monotone function of) the score difference, to improve use for human game analysis and handicap game play.
Letting <math id="A6.p2.m1" alttext="x" display="inline" intent=":literal">
<semantics>
<mi>x</mi>
<annotation encoding="application/x-tex">x</annotation>
</semantics>
</math> be the final score difference of a game, in addition to the utility for winning/losing:
<table id="A6.Ex24">
<tbody>
<tr>
<td>
</td>
<td>
<math id="A6.Ex24.m1" alttext="u_{\text{win}}(x)=\text{sign}(x)\in\{-1,1\}" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<msub>
<mi>u</mi>
<mtext>win</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mtext>sign</mtext>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>∈</mo>
<mrow>
<mo stretchy="false">{</mo>
<mrow>
<mrow>
<mo>−</mo>
<mn>1</mn>
</mrow>
<mo>,</mo>
<mn>1</mn>
</mrow>
<mo stretchy="false">}</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">u_{\text{win}}(x)=\text{sign}(x)\in\{-1,1\}</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
We also define the score utility:
<table id="A6.Ex25">
<tbody>
<tr>
<td>
</td>
<td>
<math id="A6.Ex25.m1" alttext="u_{\text{score}}(x)=c_{\text{score}}f\left(\frac{x-x_{0}}{b}\right)" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<msub>
<mi>u</mi>
<mtext>score</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<msub>
<mi>c</mi>
<mtext>score</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mi>f</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo>(</mo>
<mfrac>
<mrow>
<mi>x</mi>
<mo>−</mo>
<msub>
<mi>x</mi>
<mn>0</mn>
</msub>
</mrow>
<mi>b</mi>
</mfrac>
<mo>)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">u_{\text{score}}(x)=c_{\text{score}}f\left(\frac{x-x_{0}}{b}\right)</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where <math id="A6.p2.m2" alttext="c_{\text{score}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>c</mi>
<mtext>score</mtext>
</msub>
<annotation encoding="application/x-tex">c_{\text{score}}</annotation>
</semantics>
</math> is a parameter controlling the relative importance of score, <math id="A6.p2.m3" alttext="x_{0}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>x</mi>
<mn>0</mn>
</msub>
<annotation encoding="application/x-tex">x_{0}</annotation>
</semantics>
</math> is a parameter for centering the utility curve, <math id="A6.p2.m4" alttext="b\in[9,19]" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo>∈</mo>
<mrow>
<mo stretchy="false">[</mo>
<mrow>
<mn>9</mn>
<mo>,</mo>
<mn>19</mn>
</mrow>
<mo stretchy="false">]</mo>
</mrow>
</mrow>
<annotation encoding="application/x-tex">b\in[9,19]</annotation>
</semantics>
</math> is the width of the board and <math id="A6.p2.m5" alttext="f:\mathbb{R}\rightarrow(-1,1)" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>f</mi>
<mo lspace="0.278em" rspace="0.278em">:</mo>
<mrow>
<mi>ℝ</mi>
<mo stretchy="false">→</mo>
<mrow>
<mo stretchy="false">(</mo>
<mrow>
<mo>−</mo>
<mn>1</mn>
</mrow>
<mo>,</mo>
<mn>1</mn>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">f:\mathbb{R}\rightarrow(-1,1)</annotation>
</semantics>
</math> is the function:
<table id="A6.Ex26">
<tbody>
<tr>
<td>
</td>
<td>
<math id="A6.Ex26.m1" alttext="f(x)=\frac{2}{\pi}\arctan(x)" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>f</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo>=</mo>
<mrow>
<mfrac>
<mn>2</mn>
<mi>π</mi>
</mfrac>
<mo lspace="0.167em" rspace="0em">​</mo>
<mrow>
<mi>arctan</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">f(x)=\frac{2}{\pi}\arctan(x)</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
Refer to caption
Figure 8: Total utility as a function of score difference, when <math id="A6.F8.m4" alttext="x_{0}=0" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>x</mi>
<mn>0</mn>
</msub>
<mo>=</mo>
<mn>0</mn>
</mrow>
<annotation encoding="application/x-tex">x_{0}=0</annotation>
</semantics>
</math> and <math id="A6.F8.m5" alttext="b=19" display="inline" intent=":literal">
<semantics>
<mrow>
<mi>b</mi>
<mo>=</mo>
<mn>19</mn>
</mrow>
<annotation encoding="application/x-tex">b=19</annotation>
</semantics>
</math> and <math id="A6.F8.m6" alttext="c_{\text{score}}=0.5" display="inline" intent=":literal">
<semantics>
<mrow>
<msub>
<mi>c</mi>
<mtext>score</mtext>
</msub>
<mo>=</mo>
<mn>0.5</mn>
</mrow>
<annotation encoding="application/x-tex">c_{\text{score}}=0.5</annotation>
</semantics>
</math>.
At the start of each search, the utility is re-centered by setting <math id="A6.p3.m1" alttext="x_{0}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>x</mi>
<mn>0</mn>
</msub>
<annotation encoding="application/x-tex">x_{0}</annotation>
</semantics>
</math> to the mean <math id="A6.p3.m2" alttext="\hat{\mu}_{s}" display="inline" intent=":literal">
<semantics>
<msub>
<mover accent="true">
<mi>μ</mi>
<mo>^</mo>
</mover>
<mi>s</mi>
</msub>
<annotation encoding="application/x-tex">\hat{\mu}_{s}</annotation>
</semantics>
</math> of the neural net’s predicted score distribution at the root node. The search proceeds with the aim to maximize the sum of <math id="A6.p3.m3" alttext="u_{\text{win}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>u</mi>
<mtext>win</mtext>
</msub>
<annotation encoding="application/x-tex">u_{\text{win}}</annotation>
</semantics>
</math> and <math id="A6.p3.m4" alttext="u_{\text{score}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>u</mi>
<mtext>score</mtext>
</msub>
<annotation encoding="application/x-tex">u_{\text{score}}</annotation>
</semantics>
</math> instead of only <math id="A6.p3.m5" alttext="u_{\text{win}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>u</mi>
<mtext>win</mtext>
</msub>
<annotation encoding="application/x-tex">u_{\text{win}}</annotation>
</semantics>
</math>. Estimates of <math id="A6.p3.m6" alttext="u_{\text{win}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>u</mi>
<mtext>win</mtext>
</msub>
<annotation encoding="application/x-tex">u_{\text{win}}</annotation>
</semantics>
</math> are obtained using the game outcome value prediction of the net as usual, and estimates of <math id="A6.p3.m7" alttext="u_{\text{score}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>u</mi>
<mtext>score</mtext>
</msub>
<annotation encoding="application/x-tex">u_{\text{score}}</annotation>
</semantics>
</math> are obtained by querying the neural net for the mean and variance <math id="A6.p3.m8" alttext="\hat{\mu}_{s}" display="inline" intent=":literal">
<semantics>
<msub>
<mover accent="true">
<mi>μ</mi>
<mo>^</mo>
</mover>
<mi>s</mi>
</msub>
<annotation encoding="application/x-tex">\hat{\mu}_{s}</annotation>
</semantics>
</math> and <math id="A6.p3.m9" alttext="\hat{\sigma}_{s}^{2}" display="inline" intent=":literal">
<semantics>
<msubsup>
<mover accent="true">
<mi>σ</mi>
<mo>^</mo>
</mover>
<mi>s</mi>
<mn>2</mn>
</msubsup>
<annotation encoding="application/x-tex">\hat{\sigma}_{s}^{2}</annotation>
</semantics>
</math> of its predicted score distribution, and computing:
<table id="A6.Ex27">
<tbody>
<tr>
<td>
</td>
<td>
<math id="A6.Ex27.m1" alttext="E(u_{\text{score}})\approx\int_{-\infty}^{\infty}u_{\text{score}}(x)N(x,\hat{\mu}_{s},\hat{\sigma}_{s}^{2})dx" display="block" intent=":literal">
<semantics>
<mrow>
<mrow>
<mi>E</mi>
<mo>⁡</mo>
<mrow>
<mo stretchy="false">(</mo>
<msub>
<mi>u</mi>
<mtext>score</mtext>
</msub>
<mo stretchy="false">)</mo>
</mrow>
</mrow>
<mo rspace="0.111em">≈</mo>
<mrow>
<msubsup>
<mo>∫</mo>
<mrow>
<mo>−</mo>
<mi mathvariant="normal">∞</mi>
</mrow>
<mi mathvariant="normal">∞</mi>
</msubsup>
<mrow>
<msub>
<mi>u</mi>
<mtext>score</mtext>
</msub>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mi>N</mi>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo stretchy="false">(</mo>
<mi>x</mi>
<mo>,</mo>
<msub>
<mover accent="true">
<mi>μ</mi>
<mo>^</mo>
</mover>
<mi>s</mi>
</msub>
<mo>,</mo>
<msubsup>
<mover accent="true">
<mi>σ</mi>
<mo>^</mo>
</mover>
<mi>s</mi>
<mn>2</mn>
</msubsup>
<mo stretchy="false">)</mo>
</mrow>
<mo lspace="0em" rspace="0em">​</mo>
<mrow>
<mo rspace="0em">𝑑</mo>
<mi>x</mi>
</mrow>
</mrow>
</mrow>
</mrow>
<annotation encoding="application/x-tex">E(u_{\text{score}})\approx\int_{-\infty}^{\infty}u_{\text{score}}(x)N(x,\hat{\mu}_{s},\hat{\sigma}_{s}^{2})dx</annotation>
</semantics>
</math>
</td>
<td>
</td>
</tr>
</tbody>
</table>
where the integral on the right is estimated quickly by interpolation in a precomputed lookup table.
Since similar to a sigmoid <math id="A6.p4.m1" alttext="f" display="inline" intent=":literal">
<semantics>
<mi>f</mi>
<annotation encoding="application/x-tex">f</annotation>
</semantics>
</math> saturates far from <math id="A6.p4.m2" alttext="0" display="inline" intent=":literal">
<semantics>
<mn>0</mn>
<annotation encoding="application/x-tex">0</annotation>
</semantics>
</math>, this provides an incentive for improving the score in simple and likely ways near <math id="A6.p4.m3" alttext="x_{0}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>x</mi>
<mn>0</mn>
</msub>
<annotation encoding="application/x-tex">x_{0}</annotation>
</semantics>
</math> without awarding overly large amounts of expected utility for pursuing unlikely but large gains in score or shying away from unlikely but large losses in score. For KataGo’s main run, <math id="A6.p4.m4" alttext="c_{\text{score}}" display="inline" intent=":literal">
<semantics>
<msub>
<mi>c</mi>
<mtext>score</mtext>
</msub>
<annotation encoding="application/x-tex">c_{\text{score}}</annotation>
</semantics>
</math> was initialized to <math id="A6.p4.m5" alttext="0.5" display="inline" intent=":literal">
<semantics>
<mn>0.5</mn>
<annotation encoding="application/x-tex">0.5</annotation>
</semantics>
</math>, then adjusted <math id="A6.p4.m6" alttext="0.4" display="inline" intent=":literal">
<semantics>
<mn>0.4</mn>
<annotation encoding="application/x-tex">0.4</annotation>
</semantics>
</math> after the first two days of training.